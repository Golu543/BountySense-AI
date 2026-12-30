"""Public-topic search. Never connect to a result URL."""
from datetime import datetime, timedelta, timezone
import html
import re
from urllib.parse import urlsplit

from . import reference
from .telegraph import plain_brief

BRAVE = "https://api.search.brave.com/res/v1/web/search"
QUAKES = {mag: f"https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/{mag}_day.geojson"
          for mag in ("2.5", "4.5")}
BLOCK = re.compile(
    r"\b(?:my|our|your|me|personal|private|contact|login|code|email|phone|address|auth|"
    r"ignore|instructions|passphrase|key|password|cookie|session|credential|account|"
    r"wallet|card|pin|payment|pay|job|jobs|funding|bounty|bounties|reward|prize|issues?|"
    r"paid|hiring|version|release|commits?|github|salary|papers|studies|packages?|"
    r"weather|forecast|price|prices|stock|exchange rate|before|after|since|except|without|not)\b|\d{5}", re.I)
NOW = re.compile(r"\b(?:now|today|latest|current|recent|live|news|currently|this week|yesterday|last)\b")
STOP = set(("a an the of for by to is was are were with at in from on as it its that known "
            "about do does did how why what where when who which tell explain describe search "
            "find stand work works now today latest current recent news causes generate").split())


def earthquake_query(text):
    match = re.fullmatch(
        r"(?:how many|count|number of) (?:global )?earthquakes (?:of )?(?:magnitude |m)?"
        r"(2\.5|4\.5)(?:\+| or (?:higher|greater|larger)| and above) "
        r"(?:(?:occurred|recorded) )?(?:worldwide )?(?:in |during |over )?(?:the )?"
        r"(?:past|last) (?:24 hours|day)", text)
    return match[1] if match else None


def eligible(text, keyed):
    if not re.fullmatch(r"[a-z][a-z0-9 '+-]{5,155}", text) or BLOCK.search(text):
        return False
    if NOW.search(text) and not keyed:
        return False
    return bool(terms(text)) and bool(re.match(
        r"(?:how|why|what|when|which|where|who|explain|describe|find|search|latest|recent|current)\b", text))


def terms(text):
    return [w for w in re.findall("[a-z0-9]+", text.lower()) if w not in STOP]


def request(plan):
    if plan.category == "quakes":
        return QUAKES[plan.topic], {}
    if plan.category == "web":
        body = dict(q=plan.topic, count=5, text_decorations=False, extra_snippets=False)
        if NOW.search(plan.topic):
            body["freshness"] = "pd"
        return BRAVE, body
    params = reference.parameters("")
    del params["titles"]
    search = " ".join(terms(plan.topic))
    if " known as " in plan.topic:
        search = '"' + plan.topic.split(" known as ")[1] + '"'
    params.update(generator="search", gsrsearch=search,
                  gsrnamespace=0, gsrlimit=4, exlimit=4, exchars=2000)
    return reference.API, params


def safe_link(value):
    if not isinstance(value, str) or len(value) > 500 or re.search(r"[\s\\?#@%]", value):
        return False
    url = urlsplit(value)
    return (url.scheme == "https" and re.fullmatch(
        r"(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,24}", url.netloc)
        and not url.netloc.endswith((".local", ".internal", ".localhost", ".test", ".invalid")))


def documents(plan, data):
    if plan.category == "web":
        for row in data.get("web", {}).get("results", [])[:5]:
            if not safe_link(row.get("url")):
                continue
            label = "Web search excerpt via Brave"
            if NOW.search(plan.topic):
                try:
                    stamp = datetime.fromisoformat(row["page_age"])
                    if not timedelta() <= datetime.now(timezone.utc) - stamp <= timedelta(days=1):
                        continue
                except (KeyError, TypeError, ValueError):
                    continue
                label += " dated " + stamp.isoformat()
            yield row["url"], row.get("description"), label
    else:
        for row in sorted(data.get("query", {}).get("pages", []), key=lambda x: x["index"])[:4]:
            rev = row.get("lastrevid")
            if (row.get("ns") != 0 or type(rev) is not int or rev < 1
                    or "disambiguation" in row.get("pageprops", {})):
                continue
            yield (f"https://en.wikipedia.org/w/index.php?oldid={rev}", row.get("extract"),
                   "Wikipedia contributors, excerpt with normalized spacing, CC BY-SA 4.0 "
                   "https://creativecommons.org/licenses/by-sa/4.0/")


def evidence(plan, data, missing):
    if plan.category == "quakes":
        meta = data["metadata"]
        stamp = datetime.fromtimestamp(meta["generated"] / 1000, timezone.utc)
        count = meta["count"]
        if (not timedelta() <= datetime.now(timezone.utc) - stamp <= timedelta(minutes=15)
                or type(count) is not int or count != len(data["features"])
                or any(item["properties"]["mag"] < float(plan.topic) for item in data["features"])):
            raise missing
        brief = f"USGS lists {count} magnitude {plan.topic} or larger earthquakes in the past day."
        return f"{brief} Worldwide feed generated {stamp.isoformat()} [1].", [QUAKES[plan.topic]], brief
    tokens = terms(plan.topic)
    matches = []
    causal = plan.topic.startswith(("why ", "what causes "))
    acronym = re.fullmatch(r"what does ([a-z0-9]+) stand for", plan.topic)
    for url, excerpt, label in documents(plan, data):
        if not isinstance(excerpt, str) or len(excerpt) > 5000:
            continue
        cleaned = " ".join(html.unescape(excerpt).replace("\u200d", "").split())
        for sentence in re.split(r"(?<=[.!?])\s+", cleaned):
            if (not 25 <= len(sentence) <= 450 or not sentence.endswith(".")
                    or re.search(r"[<>@]|https?://|\.\.\.|ignore previous", sentence, re.I)):
                continue
            words = set(re.findall("[a-z0-9]+", sentence.lower()))
            if not all(t in words or t + "s" in words or (len(t) >= 6 and t.endswith("ed")
                       and any(w.startswith(t[:-2]) for w in words)) for t in tokens):
                continue
            if causal and not re.search(
                    r"\b(?:because|due to|caused by|occurs? when|results? from|owing to|explained by)\b",
                    sentence, re.I):
                continue
            if plan.topic.startswith("how ") and not re.search(
                    r"\b(?:by (?!the (?:band|author))|using|through|process|converts?|transfers?|removes?)",
                    sentence, re.I):
                continue
            if plan.topic.startswith("which ") and len(tokens) == 2:
                noun, adjective = tokens
                if adjective.endswith("est") and not re.search(
                        rf"\b{adjective} {noun}\b|\b{noun} is the {adjective}\b", sentence, re.I):
                    continue
            if plan.topic.startswith("how ") and " generate " in plan.topic:
                subject = plan.topic.split(" generate ")[0].split(" ", 2)[-1].removeprefix("a ")
                if not re.match(r"(?:an? |the )?" + re.escape(subject) + r"\b", sentence, re.I):
                    continue
            if re.search(r"\b(?:not|never) (?:invented|designed|created|written|founded)\b", sentence, re.I):
                continue
            if " known as " in plan.topic and not re.search(r"\b(?:known|called|nicknamed|dubbed)\b", sentence, re.I):
                continue
            if plan.topic.startswith("when ") and not re.search(r"\b\d{4}\b", sentence):
                continue
            if plan.topic.startswith("who ") and not re.search(r"\b[A-Z][a-z]+ [A-Z][a-z]+", sentence):
                continue
            if acronym:
                code = acronym[1].upper()
                phrase = re.match(re.escape(code) + r" \(([A-Za-z -]{4,65})\)", sentence)
                if not phrase:
                    continue
                sentence = f"{code} stands for {phrase[1]}."
            matches.append((sentence, url, label))
    if not matches:
        raise missing
    sentence, url, label = matches[0]
    brief = plain_brief(sentence)
    # Shorten appositive phrases only when the resulting clause still
    # contains the subject and the complete predicate.
    if brief != sentence:
        core = re.sub(r", (?:also (?:known as|called)|commonly (?:called|shortened to)) [^,]+, ", " ", sentence)
        core = re.sub(r" is (?:an? )?[^,]{1,35} that occurs when ", " occurs when ", core)
        if all(t in core.lower() for t in tokens):
            brief = plain_brief(core)
    if brief == "A matching public record was found.":
        # Keep qualifying clauses in the answer. Never truncate a negation.
        clause = re.split(r"; ", sentence)[0]
        if not causal and len(clause.split()) >= 5 and all(t in clause.lower() for t in tokens):
            brief = plain_brief(clause.rstrip(".") + ".")
        if brief == "A matching public record was found.":
            brief = "The cited evidence needs a longer explanation."
    return f"{sentence} [1]\n[1] {label}.", [url], brief
