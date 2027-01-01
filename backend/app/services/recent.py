"""Bounded public repository and publication lookups."""
from datetime import date, datetime, timedelta, timezone
import re
from urllib.parse import quote

from .search_policy import PERIOD, window, without_period

REPO = r"([a-z0-9][a-z0-9-]{0,38}/[a-z0-9][a-z0-9_.-]{0,99})"
REPOSITORY = re.compile(
    r"(?:(?:what is the|show|list|find) )?(latest (?:stable )?(?:github )?(?:release|version)"
    r"|recent (?:public )?(?:github |repository )?(?:activity|commits)|latest commits)"
    r" (?:in|of|for|on) (?:github )?" + REPO)
PAPER = re.compile(
    r"(?:(?:find|list|show) )?(?:(latest|recent) )?(?:(?:academic|research) )?"
    r"(?:papers|studies|research) (?:on|about) ([a-z][a-z0-9 -]{2,75}?)"
    r"(?: (?:published )?(?:since (20\d\d(?:-\d\d-\d\d)?)|(this month)))?")
REPOS = ("release", "commits")
# Project identities only. GitHub supplies the tag, publication time and URL.
LANGUAGE_REPOS = {"rust": "rust-lang/rust", "julia": "julialang/julia"}


def research(text):
    relative = PERIOD.search(text)
    if relative:
        # Crossref dates have day precision. Skip a partial first date and
        # leave sub-day queries to providers with publication timestamps.
        base = PAPER.fullmatch(without_period(text).removesuffix(" published"))
        if (not base or base[3] or base[4] or relative["unit"] in {"minute", "hour"}
                or re.search(r"\b(?:not|without|except|since|after|before|20\d\d)\b", base[2])):
            return None
        now = datetime.now(timezone.utc)
        _, start, end = window(text, now)
        first = start.date()
        if start.time() != datetime.min.time():
            first += timedelta(days=1)
        if first <= end.date() and (now.date() - first).days <= 5 * 365:
            return base[2], first.isoformat() + ("/" + str(end.date()) if end.date() < now.date() else "")
        return None
    period = re.fullmatch(r"(.+?) (?:published )?(?:between|from) (20\d\d) (?:and|to) (20\d\d)", text)
    if period:
        today = datetime.now(timezone.utc).date()
        start, end = int(period[2]), int(period[3])
        base = PAPER.fullmatch(period[1])
        if (base and not any(base[i] for i in (1, 3, 4)) and start <= end <= today.year
                and not re.search(r"\b(?:not|without|except|since|after|before|20\d\d)\b", base[2])):
            return base[2], f"{start}-01-01/{min(today, date(end, 12, 31))}"
        return None
    match = PAPER.fullmatch(text)
    if not match:
        return None
    recent, topic, since, month = match.groups()
    if not (recent or since or month) or re.search(
            r"\b(?:latest|recent|since|before|after|today|not|except|without|20\d\d|published|last)\b", topic):
        return None
    today = datetime.now(timezone.utc).date()
    if since:
        try:
            start = date.fromisoformat(since + ("-01-01" if len(since) == 4 else ""))
        except ValueError:
            return None
    else:
        start = today.replace(day=1) if month else today - timedelta(days=89)
    if 0 <= (today - start).days <= 5 * 365:
        return topic, start.isoformat()


def publication(work, start):
    try:
        parts, = work["published"]["date-parts"]
        if len(parts) != 3 or not all(type(n) is int for n in parts):
            return None
        day = date(*parts)
    except (KeyError, ValueError, TypeError):
        return None
    start, _, end = start.partition("/")
    today = datetime.now(timezone.utc).date().isoformat()
    if start <= day.isoformat() <= min(end or today, today):
        return day.isoformat()


def endpoint(plan):
    url = "https://api.github.com/repos/" + plan.topic
    if plan.category == "release":
        return url + "/releases/latest", {}
    since = datetime.now(timezone.utc) - timedelta(days=7)
    return url + "/commits", {"since": since.isoformat(timespec="seconds"), "per_page": 5}


def release_brief(repo, tag):
    sentence = f"The latest GitHub release of {repo} is {tag}."
    if len(sentence) > 80:
        sentence = f"The latest release is {tag}."
    return sentence


def repository(plan, data, missing):
    base = "https://github.com/" + plan.topic
    now = datetime.now(timezone.utc)
    if plan.category == "release":
        tag = data["tag_name"]
        if (data["draft"] is not False or data["prerelease"] is not False
                or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.+_/-]{0,99}", tag)
                or any(part in ("", ".", "..") for part in tag.split("/"))):
            raise missing
        if plan.intent == "stable" and not re.fullmatch(r"v?\d+\.\d+\.\d+", tag):
            raise missing
        url = base + "/releases/tag/" + quote(tag, safe="/+")
        published = datetime.fromisoformat(data["published_at"])
        if (published > now or data["html_url"].casefold() != url.casefold()
                or not data["html_url"].endswith("/" + tag)):
            raise missing
        return (f"GitHub marks {tag} as the latest release of {plan.topic}, published "
                f"{published.isoformat()} [1]. Check the release notes for compatibility.",
                [url], release_brief(plan.topic, tag))
    if not isinstance(data, list) or len(data) > 5:
        raise ValueError
    lines, urls = [], []
    for item in data:
        sha = item["sha"]
        if not re.fullmatch("[a-f0-9]{40}", sha):
            raise ValueError
        url = base + "/commit/" + sha
        stamp = datetime.fromisoformat(item["commit"]["committer"]["date"])
        if (item["html_url"].casefold() != url or url in urls
                or not now - timedelta(days=7) <= stamp <= now):
            continue
        urls.append(url)
        lines.append(f"[{len(urls)}] {sha[:12]} committed {stamp.isoformat()}")
    if not urls:
        raise missing
    return (f"Default branch of {plan.topic}, sampled commits in the last seven days:\n"
            + "\n".join(lines), urls, f"The sampled default branch includes commit {lines[0].split()[1]}.")
