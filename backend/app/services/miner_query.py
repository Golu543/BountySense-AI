"""Small, deliberately closed grammar for GitHub bounty searches."""
from dataclasses import dataclass
from decimal import Decimal
from datetime import timedelta
import re

LANGUAGES = ("python", "typescript", "javascript", "go", "rust", "java", "ruby", "php")
SKILLS = ("react", "fastapi", "django", "pytest", "vue", "node.js", "flask")
NUMBER = r"\$?\s*(\d{1,6}(?:\.\d{1,2})?)\b"
RANGE = re.compile(r"\bbetween\s+" + NUMBER + r"\s+and\s+" + NUMBER)
BOUND = re.compile(r"\b(above|over|more than|at least|below|under|less than|at most)\s+" + NUMBER)
TARGET = re.compile(r"\b(?:bount(?:y|ies)|issues?|tasks?|opportunit(?:y|ies))\b")


def discovery(text):
    """Reserve bounty and developer filters, not every mention of a social issue."""
    if not TARGET.search(text):
        return False
    words = set(re.findall(r"[\w.]+", text))
    return bool(re.search(r"\bbount(?:y|ies)\b", text)
                or words.intersection((*LANGUAGES, *SKILLS, "github", "developer", "developers",
                                       "paid", "reward", "rewards", "beginner", "open-source"))
                or "$" in text or TARGET.fullmatch(text))


class Unsupported(ValueError):
    pass


@dataclass(frozen=True)
class Filters:
    language: str | None
    skill: str | None
    minimum: Decimal
    maximum: Decimal
    beginner: bool
    low_competition: bool
    window: str = ""

    def since(self, now):
        if self.window == "today":
            return now.replace(hour=0, minute=0, second=0, microsecond=0)
        if self.window == "this week":
            return (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
        return now - timedelta(hours=24 if "24 hours" in self.window else 168)


def parse(query: str) -> Filters:
    text = " ".join(query.lower().split())
    if not TARGET.search(text):
        raise Unsupported("Only GitHub bounty and issue searches are supported.")
    # Occupation words describe the intended audience, never eligibility.
    text = re.sub(r"\b(?:developers?|programmers?)\b", "", text)
    text = " ".join(text.split())
    text = re.sub(r"^(?:find|show|list|search for) (?:me )?(?:the )?", "", text)
    text = re.sub(r"^(?:latest|newest)\b", "recent", text)
    text = text.replace("past 7 days", "last 7 days").replace("past 24 hours", "last 24 hours")
    window = ""
    period = re.search(r" (?:posted |added |published )?(today|this week|(?:in the )?last (?:24 hours|7 days))[.!?]?$", text)
    if period:
        window = period[1]
        text = re.sub(r"^(?:new|recent) ", "", text[:period.start()])
    elif re.match(r"^(?:new|recent) ", text):
        window = "last 7 days"
        text = text.split(" ", 1)[1]
    intro = re.fullmatch(r"i know ([\w.+]+) and ([\w.+]+)\.\s*find suitable (bounties|issues|tasks)[.!]?", text)
    if intro:
        text = " ".join(intro.groups())
    text = re.sub(r"\band (?=(?:with )?fixed(?:[ -]price)? rewards?\b)", "", text)
    text = re.sub(r"\b(?:with )?fixed(?:[ -]price)? rewards?\b", "", text)
    text = re.sub(r"\bfixed(?:[ -]price)? (?=(?:[\w.+-]+ )?bount(?:y|ies)\b)", "", text)
    text = " ".join(text.split())
    text = re.sub(r"(?<=\S) and (?=low[ -]competition\b|beginner\b|good first\b)", " ", text)
    text = re.sub(r"\b(?:with )?rewards? (?=above|over|more than|at least|below|under|less than|at most|between)", "", text)
    if re.search(r"\b(?:not|except|excluding|without|or)\b", text):
        raise Unsupported("Use positive constraints only.")
    low, high = Decimal("0.01"), Decimal("100000")
    if match := RANGE.search(text):
        low, high = map(Decimal, match.groups())
        text = RANGE.sub(" ", text, count=1)
    elif match := BOUND.search(text):
        op, amount = match.groups()
        value = Decimal(amount)
        if op in ("above", "over", "more than", "at least"):
            low = value if op == "at least" else value + Decimal("0.01")
        else:
            high = value if op == "at most" else value - Decimal("0.01")
        text = BOUND.sub(" ", text, count=1)
    if not Decimal("0.01") <= low <= high <= 100000:
        raise Unsupported("Use one ordered USD range from $0.01 to $100000.")

    beginner = re.compile(r"\b(?:beginner(?:[ -]friendly|s)?|good first|easy)\b")
    competition = re.compile(r"\blow[ -]competition\b")
    easy, quiet = bool(beginner.search(text)), bool(competition.search(text))
    text = competition.sub(" ", beginner.sub(" ", TARGET.sub(" ", text)))
    text = re.sub(r"\b(?:please|find|show|me|search|for|list|github|open[- ]source|open|paid|with|in|on|usd|the|a|some)\b",
                  " ", text)
    tokens = set(text.strip(" .?!").split())
    languages, skills = tokens.intersection(LANGUAGES), tokens.intersection(SKILLS)
    if tokens - languages - skills or len(languages) > 1 or len(skills) > 1:
        raise Unsupported("Unknown or ambiguous filters. Use one supported language and skill.")
    if not languages and not skills and not re.search(r"\bbount(?:y|ies)\b", query, re.I):
        raise Unsupported("Specify a bounty, supported language or skill.")
    return Filters(next(iter(languages), None), next(iter(skills), None), low, high, easy, quiet, window)
