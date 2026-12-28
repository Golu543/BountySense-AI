"""One optional root BOUNTIES.md lookup. Never promote board rows to verified issues."""
import base64
from decimal import Decimal
import re

from .verify import ISSUE, PRICE, STOP
from ...services.miner_query import LANGUAGES

TITLE = re.compile(r"\[bounty\]\s+([a-z0-9-]{2,80})", re.I)
HEADING = re.compile(r"###\s+" + chr(96) + TITLE.pattern + chr(96) +
                     r"\s+[-\u2013\u2014]\s+\$(\d{1,6}(?:\.\d{1,2})?)", re.I)
LANGUAGE = re.compile(r"(?im)^\s*(?:task |required )?language\s*[:=-]\s*([\w+#.-]+)")
LANGUAGE_TAG = re.compile(r"\[(" + "|".join(LANGUAGES) + r")\]", re.I)
UNAVAILABLE = re.compile(r"\b(?:withdrawn|unpaid|credits?|tokens?|pending funding|USDC|USDT|EUR|GBP)\b", re.I)
TAKEN = re.compile(r"\b(?:claimed|assigned|reserved|taken|closed|paid out|completed|expired)\b"
                   r"|\b(?:i|we) (?:claim|am claiming|are claiming)\b"
                   r"|(?m:^\s*/(?:claim|attempt|start)\b)", re.I)


def settlement_mentions(text):
    """Names only, never an inference about denomination or payment."""
    return [name for name, pattern in (
        ("GitHub Sponsors", r"\bgithub sponsors\b"), ("Ko-fi", r"\bko-?fi\b"),
        ("Bitcoin", r"\b(?:btc|bitcoin)\b"), ("Lightning", r"\b(?:btc/ln|lightning network)\b"),
        ("PayPal", r"\bpaypal\b"), ("Bank transfer", r"\bbank transfer\b"),
    ) if re.search(pattern, text, re.I)]


def task_languages(text):
    return ({name.casefold().rstrip(".") for name in LANGUAGE.findall(text.replace("**", ""))}
            | set(LANGUAGE_TAG.findall(text.lower())))


def reviewable(item, row, filters):
    """Only cite a matching board as separate, unconfirmed evidence."""
    if (not row["timeline_complete"] or item.get("assignees") or row["proposal_signals"]
            or row["open_prs_seen"] or row.get("uncertain_unit") or row.get("claim_seen")
            or row["status"] not in ("manual_review", "unclear_or_conflicting")):
        return False
    if row["status"] != "manual_review" and any(
            e["kind"] == "repo_role_amount" for e in row["evidence"]):
        return False
    languages = task_languages(item["title"] + "\n" + (item.get("body") or ""))
    languages.update(label["name"].lower() for label in item["labels"]
                     if label["name"].lower() in LANGUAGES)
    return not filters.language or not languages or languages == {filters.language}


def referenced(items):
    repos = {}
    for item in items:
        repo = ISSUE.fullmatch(item["html_url"])[1]
        if ("bounties.md" in (item["body"] or "").lower()
                and TITLE.fullmatch(item["title"]) and item["state"] == "open"):
            repos[repo] = repos.get(repo, 0) + 1
    return max(repos, key=repos.get, default=None)


def listings(data, repo):
    if (data["type"] != "file" or data["path"] != "BOUNTIES.md" or data["encoding"] != "base64"
            or not 0 < data["size"] <= 100_000 or len(data["content"]) > 150_000):
        raise ValueError
    url = data["html_url"]
    if not re.fullmatch(re.escape("https://github.com/" + repo) + r"/blob/[\w.-]+/BOUNTIES\.md", url):
        raise ValueError
    raw = base64.b64decode("".join(data["content"].split()), validate=True)
    if len(raw) != data["size"]:
        raise ValueError
    found = {}
    active = False
    key = None
    document = raw.decode()
    header = document.split("\n## ", 1)[0]
    methods = settlement_mentions(header) if re.search(r"\bpayment via\b", header, re.I) else []
    for number, line in enumerate(document.splitlines(), 1):
        if line.startswith(("# ", "## ", "### ")):
            key = None
        if line.startswith("## "):
            active = bool(re.fullmatch(r"##\s+(?:\U0001f7e2\s+)?currently open", line.strip(), re.I))
        elif line.startswith("# "):
            active = False
        match = HEADING.fullmatch(line.strip()) if active else None
        if match:
            name, amount = match.groups()
            key = name.lower()
            found[key] = None if key in found else (amount, f"{url}#L{number}", [], methods)
        elif key and found[key]:
            amount, _, languages, _ = found[key]
            prices = {Decimal(m[1].replace(",", "") + (m[2] or "")) for m in PRICE.finditer(line)}
            if (TAKEN.search(line) or STOP.search(line) or UNAVAILABLE.search(line)
                    or prices - {Decimal(amount)}):
                found[key] = None
            else:
                languages.extend(task_languages(line))
    return found


def evidence(repo, items, offers, filters):
    for item in items:
        title = TITLE.fullmatch(item["title"])
        if (not title or ISSUE.fullmatch(item["html_url"])[1] != repo
                or item["state"] != "open" or item["assignees"]):
            continue
        text = item.get("body") or ""
        if TAKEN.search(text):
            continue
        entry = offers.get(title[1].lower())
        if not entry:
            continue
        languages = task_languages(text) | set(entry[2])
        if filters.language and languages and languages != {filters.language}:
            continue
        amounts = item.get("reviewed_amounts", set())
        if (filters.minimum <= Decimal(entry[0]) <= filters.maximum
                and (not amounts or amounts == {Decimal(entry[0])})):
            yield title[1], entry[0], entry[1], item["html_url"]
