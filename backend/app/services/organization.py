"""Read only the requested field on an exact organization article revision."""
from datetime import datetime, timedelta, timezone
import re


def executive(text):
    text = re.sub(r"\bchief executive(?: officer)?\b", "ceo", text)
    text = re.sub(r"^(?:who is |who (?:serves|acts) as |what is the name of |find )?(?:the )?", "", text)
    text = re.sub(r"^(?:current|present) | (?:today|currently|now|right now)$", "", text)
    match = re.fullmatch(r"ceo (?:of|at|for) (.+)|(.+?)(?:'s)? (?:current )?ceo", text)
    if match:
        name = match[1] or match[2]
        if re.fullmatch(r"[a-z][a-z0-9 &.'-]{1,60}", name) and not re.search(
                r"\b(?:and|or|of|at|for|in|former|previous|who|was|is|the|my|our|your|private|20\d\d)\b", name):
            return name


def parameters(name, field):
    query = dict(action="query", format="json", formatversion=2, prop="revisions|pageprops",
                 rvprop="timestamp|content|ids", rvslots="main", rvsection=0,
                 ppprop="disambiguation")
    if field == "ceo":
        query.update(generator="search", gsrsearch=f'intitle:"{name}" "CEO"', gsrlimit=4, gsrnamespace=0)
    else:
        query.update(titles=name, redirects=1)
    return query


def company(title):
    return re.sub(r"(?:,? (?:incorporated|inc\.?|corp\.?|corporation|ltd\.?|\(company\)))$", "",
                  title.casefold())


def key_people(box):
    # Remove comments, citations and link targets before binding a single
    # parenthesized role to its adjacent name inside the key_people field.
    box = re.sub(r"<!--.*?-->|<ref\b[^>]*?/>|<ref\b[^>]*>.*?</ref>", "", box, flags=re.S | re.I)
    field = re.search(r"^\s*\|\s*key[ _]people\s*=\s*(.{1,2000}?)(?=\n\s*\|\s*\w[\w ]*=|\n\}\})",
                      box, re.I | re.M | re.S)
    if not field:
        return
    value = re.sub(r"\[\[(?:[^\[\]|]+\|)?([^\[\]|]+)\]\]", r"\1", field[1])
    role = r"(?:CEO|chief executive officer)"
    if len(re.findall(r"\b" + role + r"\b", value, re.I)) != 1:
        return
    match = re.search(r"(?:^|[|*\n])\s*([A-Z][\w.'’-]+(?: [A-Z][\w.'’-]+){1,5})\s*"
                      r"\((?i:(?:(?:chair(?:man|person)?|president) (?:and|&) )?" + role + r")\)", value)
    if match:
        return match[1]


def infobox(content):
    start = re.search(r"\{\{infobox[ _](?:company|organi[sz]ation|geopolitical organization)\b", content, re.I)
    if start:
        depth = 0
        for token in re.finditer(r"\{\{|\}\}", content[start.start():]):
            depth += 1 if token[0] == "{{" else -1
            if depth == 0:
                return content[start.start():start.start() + token.end()]


def evidence(plan, data, missing):
    pages = [p for p in data.get("query", {}).get("pages", [])
             if p.get("ns") == 0 and "disambiguation" not in p.get("pageprops", {})
             and "missing" not in p and company(p["title"]) == company(plan.topic)]
    if len(pages) != 1:
        raise missing
    page, = pages
    rev, = page["revisions"]
    stamp = datetime.fromisoformat(rev["timestamp"])
    if (type(rev["revid"]) is not int or rev["revid"] < 1 or stamp.tzinfo is None
            or not timedelta() <= datetime.now(timezone.utc) - stamp <= timedelta(
                days=30 if plan.intent == "ceo" else 365)):
        raise missing
    content = rev["slots"]["main"]["content"]
    box = infobox(content)
    if not box:
        raise missing
    label = page["title"].removesuffix(" (company)").removesuffix(".")
    if plan.intent == "ceo":
        name = key_people(box)
        if not name:
            raise missing
        brief = f"{name} is listed as CEO of {label}."
    elif plan.intent == "headquarters":
        address = re.search(r"^\|\s*(?:headquarters(?:_location)?|location_city)\s*=[ \t]*(.+)$", box, re.M | re.I)
        raw = address[1].split("<ref")[0] if address else ""
        # Prefer a structured city/region link to a street address or campus label.
        city = re.search(r"\[\[([\w '-]+, [\w '-]+)\]\]", raw)
        place = city[1] if city else re.sub(r"\[\[([^]|]+)\]\]", r"\1", raw)
        if not re.fullmatch(r"[\w ,'-]{3,60}", place):
            raise missing
        brief = f"{label} is headquartered in {place.strip()}."
    else:
        date = re.search(r"^\|\s*(?:formation|founded)\s*=\s*\{\{start date(?: and age)?\|(\d{4})\|"
                         r"(\d\d?)\|(\d\d?)(?:\||\})", box, re.I | re.M)
        if not date:
            date = re.search(r"^\|\s*established_event(\d+)\s*=\s*[^\n]*\bcharter entered into force\s*\n"
                             r"\|\s*established_date\1\s*=\s*\{\{start date(?: and age)?\|"
                             r"(\d{4})\|(\d\d?)\|(\d\d?)(?:\||\})", box, re.I | re.M)
        if not date:
            raise missing
        day = datetime(*map(int, date.groups()[-3:])).date()
        if day > stamp.date():
            raise missing
        brief = (f"The founding charter of {label} entered into force on {day}."
                 if len(date.groups()) == 4 else f"{label} was founded on {day}.")
    url = f"https://en.wikipedia.org/w/index.php?oldid={rev['revid']}"
    return f"{brief} Wikipedia infobox, revision dated {stamp.date()} [1].", [url], brief
