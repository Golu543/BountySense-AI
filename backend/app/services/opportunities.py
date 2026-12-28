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
        terms = [f"label:bounty {target}", f'bounty in:title "{other}"']
        if len(skills) > 2:
            terms.append(f'bounty "{skills[2]}" in:title,body no:assignee')
        elif self.difficulty == "beginner":
            terms.append(f'label:"good first issue" bounty {target}')
        else:
            terms.append(f'"{anchor}" "BOUNTIES.md" in:body' if anchor not in ("react", "javascript", "typescript")
                         else 'repo:Expensify/App label:"Help Wanted" no:assignee')
        return [f"is:issue is:open is:public {term}" for term in terms]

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


def task_hits(text, skills):
    # Keep explicit requirements separate from related tooling. Ignore quotes,
    # disclaimers and keyword lists that do not describe work.
    relevant = []
    for clause in re.split(r"[\n;]|[.!?]\s+", text):
        if clause.lstrip().startswith((">", '"', "“")) or re.search(
                r"\b(?:not|no|without|unrelated|irrelevant|ignore|keywords?|tags?|instead of)\b", clause, re.I):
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
    text = "\n".join([item["title"], item["body"] or "", *labels])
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
                         limited=sample.limited, failures=sorted(sample.failures),
                         oldest_evidence=sample.timestamp),
    }


def timestamp(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat(timespec="seconds")
