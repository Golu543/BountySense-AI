"""Developer preferences and transparent ranking for the bounded GitHub sample."""
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal
import re

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..integrations.github.boards import task_languages
from .rank import skill_hits
from .priority import explain
from .miner_query import Filters, LANGUAGES

SKILLS = {"python", "fastapi", "django", "flask", "react", "javascript", "typescript",
          "node.js", "mongodb", "sql", "c++", "pytest", "ai", "machine learning"}
ECOSYSTEM = {
    "python": {"fastapi", "flask", "django", "pytest"},
    "javascript": {"react", "node.js"},
    "typescript": {"react", "node.js"},
    "c++": {"cmake", "googletest", "catch2"},
}
SKILLS.update(ECOSYSTEM["c++"])
EASY = {"good first issue", "beginner", "beginner friendly", "beginner-friendly", "easy"}
HARD = {"hard", "advanced", "complex", "expert"}


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)
    skills: tuple[str, ...] = Field(min_length=1, max_length=len(SKILLS))
    minimum_reward: Decimal = Field(default=Decimal("0.01"), gt=0, le=100000, decimal_places=2)
    maximum_reward: Decimal = Field(default=Decimal("100000"), gt=0, le=100000, decimal_places=2)
    currency: Literal["USD"] = "USD"
    difficulty: Literal["any", "beginner"] = "any"
    competition: Literal["any", "low"] = "any"
    limit: int = Field(default=10, strict=True, ge=1, le=30)

    @field_validator("minimum_reward", "maximum_reward", mode="before")
    @classmethod
    def numeric(cls, value):
        if type(value) not in (int, float, Decimal):
            raise ValueError("Expected a numeric USD amount")
        return value

    @field_validator("skills")
    @classmethod
    def supported(cls, value):
        skills = tuple(s.strip().casefold() for s in value)
        if not set(skills) <= SKILLS or len(set(skills)) != len(skills):
            raise ValueError("Use distinct supported skills")
        return skills

    @model_validator(mode="after")
    def ordered(self):
        if self.minimum_reward > self.maximum_reward:
            raise ValueError("Reversed reward bounds")
        return self

    def queries(self):
        # Keep streams stable across pagination. Prioritize the first three skills.
        skills = self.skills
        anchor = skills[0]
        target = (f"language:{anchor}" if anchor in (*LANGUAGES, "c++")
                  else f'"{anchor}"')
        other = skills[1] if len(skills) > 1 else anchor

        def scoped(skill):
            if skill in (*LANGUAGES, "c++"):
                return f'bounty OR "USD" in:title language:{skill}'
            return f'label:bounty "{skill}" in:title,body'

        second = scoped(other) if other != anchor else (
            scoped(anchor) if anchor in (*LANGUAGES, "c++") else f'"{anchor}" "USD" in:title,body')
        terms = [f"label:bounty {target}" + ("" if target.startswith("language:") else " in:title,body"),
                 second]
        if len(skills) > 2:
            terms.append(scoped(skills[2]))
        elif self.difficulty == "beginner":
            terms.append(f'label:"good first issue" bounty {target}')
        else:
            terms.append(f'"{anchor}" "BOUNTIES.md" in:body' if anchor not in ("react", "javascript", "typescript")
                         else 'repo:Expensify/App label:"Help Wanted" no:assignee')
        # These repositories syndicate other projects' issues. Keep original sources.
        scope = ("is:issue is:open is:public -label:zero-bounty "
                 "-repo:Bx1-dev/bounty-board -repo:zhangjiayang6835-cyber/bounty-plaza "
                 "-repo:alfrexo95/bounty-bot")
        return [f"{scope} {term}" for term in terms]

    def bounds(self):
        return Filters(None, None, self.minimum_reward, self.maximum_reward, False, False)


PORT = re.compile(
    r"\bport(?:ing)?\s+(?:(?:a|an|the)\s+)?(?:from\s+)?([\w+#.-]+)"
    r"(?:\s+[\w-]+){0,6}?\s+(?:to|into)\s+([\w+#.-]+)", re.I)


def language_roles(text):
    sources, targets = set(), set()
    for line in text.splitlines():
        if line.lstrip().startswith(">") or re.search(r"\b(?:not|never|don't)\b", line, re.I):
            continue
        normalized = re.sub(r"\b(port(?:ing)?)\s+(?:[\w-]+\s+){1,6}from\s+", r"\1 from ", line.lower())
        for source, target in PORT.findall(normalized):
            source, target = source.rstrip("."), target.rstrip(".")
            if source in SKILLS | set(LANGUAGES) and target not in {"the", "a", "an"}:
                sources.add(source)
                targets.add(target)
    return dict(source_languages=sorted(sources), target_languages=sorted(targets),
                related_skills=sorted(sources - targets))


# Only an explicit work location implies a skill. Paths in logs and URLs do not.
MODULE_PREFIX = re.compile(r"^\s*(?:module|target file|file to (?:edit|change)):\s*", re.I)
MODULE = re.compile(MODULE_PREFIX.pattern + r"[^\s]+\.(py|tsx?|jsx?)\.?(?=\s|$|[,()])", re.I)
EXTENSIONS = {"py": "python", "ts": "typescript", "tsx": "typescript",
              "js": "javascript", "jsx": "javascript"}
INCIDENTAL = re.compile(
    r"(?i)^\s*(?:[-#]+\s*)?(?:(?:repository|repo|primary) language|metadata|"
    r"(?:this |the )?(?:repo|repository|project) (?:uses|is written in)|"
    r"historical reference|previous implementation|environment|toolchain|dependencies|tested (?:on|with)|reproduced (?:on|with)|"
    r"run\s+[^\n]*\.(?:py|js|ts)\b|i (?:ran|tested|reproduced)|"
    r"macOS \d|debian \d|ubuntu \d|generated by|related links)\b"
    r"|\b(?:only used for|used only for|for reference only|unrelated to)\b")


EXCLUDED_FILE = re.compile(
    r"\b(?:(?:do not|don't|never|must not|should not|not to)\s+(?:edit|modify|change|touch|update)"
    r"|(?:must|should) (?:not be|remain) (?:modified|edited|changed|unchanged)"
    r"|read[- ]only|leave (?:it |this file )?unchanged|historical|reference only|obsolete|previously|"
    r"deprecated|excluded?|for (?:context|reference) only|not (?:a )?target)\b", re.I)
# Split only at clause boundaries. Preserve internal dots in versions, paths,
# abbreviations and Node.js, and retain punctuation immediately after links.
BOUNDARY = re.compile(
    r";|(?<!\be\.g)(?<!\bi\.e)(?<!\bvs)[.!?]\s+"
    r"|(?:,\s*|\s+but\s+)(?=[\w.+#-]+ (?:is |are )?(?:not )?(?:required|preferred|needed|necessary)\b)"
    r"|(?:,\s*|\s+but\s+)(?=(?:not|instead of|rather than)\b)"
    r"|\s+(?=(?:instead of|rather than)\b)"
    r"|(?:[,:]\s+(?:but\s+)?|\s+(?:but|and)\s+)(?=(?:please\s+)?(?:use|implement|fix|add|build|write|update|create|support|port)\b)", re.I)


def task_text(text):
    text = re.sub(r"<!--[\s\S]*?(?:-->|\Z)", "", text)
    text = re.sub(r"(?m)^[ \t]*(?P<fence>`{3}|~~~)[^\n]*\n[\s\S]*?(?:^[ \t]*(?P=fence)|\Z)", "", text)
    text = re.sub(r"https?://[^\s]+", lambda m: m[0][-1] if m[0][-1] in ".!?;," else "", text)
    lines = text.replace("**", "").replace("`", "").splitlines()
    for number, line in enumerate(lines):
        if line.lstrip().startswith((">", '"', "\u201c")):
            continue
        line = re.sub(r"\bnot only\s+", "", line, flags=re.I)
        clauses = BOUNDARY.split(line)
        for index, clause in enumerate(clauses):
            if INCIDENTAL.search(clause):
                continue
            if MODULE_PREFIX.match(clause):
                module = MODULE.match(clause)
                following_line = lines[number + 1] if number + 1 < len(lines) else ""
                follow = clauses[index + 1] if index + 1 < len(clauses) else following_line
                if module and not EXCLUDED_FILE.search(clause) and not EXCLUDED_FILE.match(follow.strip()):
                    yield EXTENSIONS[module[1].lower()]
                continue
            # "Use X not Y" contrasts skills. Keep "X is not required" negative.
            negative = re.search(r"\bnot\s+(?:required|necessary|needed|preferred|supported|wanted)\b"
                                 r"(?:\s+for\s+(.+))?", clause, re.I)
            if negative:
                if negative[1] and re.search(r"\b(?:work|fix|task|implementation)\b", negative[1], re.I):
                    yield negative[1]
                continue
            contrast = re.search(r"(\S+)\s+not\s+(.+)", clause, re.I)
            if contrast and skill_hits(contrast[1], SKILLS) and skill_hits(contrast[2], SKILLS):
                clause = clause[:contrast.end(1)]
            yield re.split(r"\s+without\s+", clause, maxsplit=1, flags=re.I)[0]


def task_hits(text, skills):
    # Keep explicit requirements separate from related tooling. Ignore quotes,
    # disclaimers and keyword lists that do not describe work.
    text = "\n".join(task_text(text))
    relevant = []
    for clause in text.splitlines():
        if clause.lstrip().startswith((">", '"', "“")) or re.search(
                r"\b(?:not|no|without|unrelated|irrelevant|ignore|keywords?|tags?|rather than|instead of)\b", clause, re.I):
            continue
        if len(skill_hits(clause, SKILLS)) > 5:
            continue
        relevant.append(clause)
    cleaned = "\n".join(relevant)
    required = task_languages(cleaned)
    hits = set(skill_hits(cleaned, skills))
    if required:
        compatible = required.union(*(ECOSYSTEM.get(lang, set()) for lang in required))
        hits &= compatible
    roles = language_roles(cleaned)
    if roles["target_languages"]:
        hits -= set(roles["related_skills"])
        hits -= {tool for lang in roles["related_skills"] for tool in ECOSYSTEM.get(lang, ())
                 if tool not in roles["target_languages"]}
    return sorted(hits)


def match(item, profile):
    labels = {v["name"].lower() for v in item["labels"]}
    text = "\n".join([item["title"], item["body"] or ""])
    hits = task_hits(text, profile.skills)
    difficulty = "advanced" if labels & HARD else "beginner" if labels & EASY else "unknown"
    return hits, difficulty


def score(result, item, profile, lead, evidence):
    explain(lead, item, profile.bounds(), evidence=evidence)
    competition = result["competition"]
    parts = {
        "skills": round(40 * len(result["matched_skills"]) / len(profile.skills)),
        "evidence": {"OWNER": 25, "MEMBER": 22, "COLLABORATOR": 19}[lead["source_role"]],
        "competition": max(0, 15 - 3 * competition["interest_signals"]),
        "complexity": {"beginner": 10, "unknown": 4, "advanced": 0}[result["difficulty"]],
        "freshness": lead["breakdown"]["freshness"],
    }
    result.update(priority_score=sum(parts.values()), breakdown=parts)


def report(sample):
    ranked = sorted(sample.matches, key=lambda x: (-x["priority_score"], x["url"]))
    funnel = dict(filtered=sample.scanned - sample.complete - sample.pending - sample.incomplete,
                  pending=sample.pending, incomplete=sample.incomplete,
                  verified_held=sample.complete - len(ranked), ranked=len(ranked))
    return {
        "opportunities": ranked[:sample.limit],
        "held": sample.held,
        "board_references": [dict(issue=url, source=source, advertised_usd=amount)
                             for _, amount, source, url in sample.board],
        "coverage": dict(funnel=funnel, discovered=sample.scanned, repositories=sample.repositories,
                         verified=sample.complete, available=len(ranked), rejected=dict(sample.rejected),
                         classifications=dict(sample.classes), pending=sample.pending,
                         incomplete=sample.incomplete + sample.pending,
                         complete=not sample.partial, page=sample.page, more=sample.has_next,
                         page_review_complete=not (sample.pending or sample.incomplete),
                         next_page=sample.next_page, page_limit=sample.page_limit,
                         retryable=sample.retryable, terminal_incomplete=sample.terminal_incomplete,
                         limited=sample.limited, failures=sorted(sample.failures),
                         oldest_evidence=sample.timestamp),
    }


def timestamp(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat(timespec="seconds")
