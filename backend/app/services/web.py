"""Public-topic search. Never connect to a result URL."""
from datetime import datetime, timedelta, timezone
import html
import re
from urllib.parse import urlsplit

from . import reference
from .telegraph import plain_brief

BRAVE = "https://api.search.brave.com/res/v1/web/search"
NEWS = "https://api.gdeltproject.org/api/v2/doc/doc"
QUAKES = {mag: f"https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/{mag}_day.geojson"
          for mag in ("2.5", "4.5", "all")}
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


def sensitive(text):
    return (BLOCK.search(text) or not re.fullmatch(r"[a-z][a-z0-9 ,'+&()-]{1,255}", text)
            or re.search(r"\b(?:confidential|ssn|passport|personal|private|mine|bank account)\b", text))


def news_topic(text):
    words = [w for w in terms(text) if w not in {
        "new", "this", "week", "developments", "headlines", "updates"}]
    return " ".join(words)


def headlines(text):
    return bool(re.search(r"\b(?:news|developments|headlines|updates|new in)\b", text))


def eligible(text, keyed):
    if sensitive(text) or not terms(text):
        return False
    if NOW.search(text) and not keyed:
        if re.search(r"\b(?:decision|interest rates?|monetary policy)\b", text):
            return False
        if headlines(text):
            # Article text cannot prove publisher origin or a specific publisher.
            return bool(news_topic(text)) and not re.search(r"\b(?:from|published by|written by)\b", text)
        # Unspecified offices and events need an entity or competition.
        return len(terms(text)) > 1 and not re.search(r"\b(?:last|yesterday)\b", text)
    return True


def acronym(text):
    return re.fullmatch(r"(?:what does |what is the (?:full form|meaning) of |expand )"
                        r"([a-z0-9]{2,10})(?: stand for| mean)?", text)


def terms(text):
    return [w for w in re.findall("[a-z0-9]+", text.lower()) if w not in STOP]


def request(plan):
    if plan.category == "quakes":
        return QUAKES[plan.topic], {}
    if plan.category == "news":
        return NEWS, dict(query='"' + news_topic(plan.topic) + '" sourcelang:english',
                          mode="artlist", maxrecords=10, timespan="7d", format="json", sort="datedesc")
    if plan.category == "web":
        body = dict(q=plan.topic, count=5, text_decorations=False, extra_snippets=False)
        if NOW.search(plan.topic):
            body["freshness"] = "pd"
        return BRAVE, body
    params = reference.parameters("")
    del params["titles"]
    search = " ".join(terms(plan.topic))
    if match := acronym(plan.topic):
        search = ('intitle:' if plan.category == "expansion" else '') + match[1].upper()
    if " known as " in plan.topic:
        search = '"' + plan.topic.split(" known as ")[1] + '"'
    if plan.category == "phrase":
        search = '"' + " ".join(terms(plan.topic)) + '"'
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
    if plan.category == "news":
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(days=7)
        if "this week" in plan.topic:
            cutoff = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0)
        if "today" in plan.topic:
            cutoff = now.replace(hour=0, minute=0, second=0)
        phrase = news_topic(plan.topic)
        for article in data.get("articles", [])[:10]:
            link, title = article.get("url"), article.get("title", "")
            if not safe_link(link) or not isinstance(title, str):
                continue
            seen = datetime.strptime(article["seendate"], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
            brief = title.rstrip(".") + "."
            if (phrase and phrase in title.lower() and cutoff <= seen <= now
                    and len(title.split()) >= 5 and plain_brief(brief) == brief):
                return f'GDELT indexed this headline on {seen.date()} [1]: {title}', [link], brief
        raise missing
    tokens = terms(plan.topic)
    matches = []
    causal = plan.topic.startswith(("why ", "what causes "))
    abbreviation = acronym(plan.topic)
    if causal:
        tokens = [t for t in tokens if t not in ("occur", "happen")]
    if abbreviation:
        tokens = [abbreviation[1]]
    for url, excerpt, label in documents(plan, data):
        if not isinstance(excerpt, str) or len(excerpt) > 5000:
            continue
        cleaned = " ".join(html.unescape(excerpt).replace("\u200d", "").split())
        for sentence in re.split(r"(?<=[.!?])\s+", cleaned):
            if plan.category == "fulltext" and NOW.search(plan.topic):
                # Page edits alone cannot establish when the event occurred.
                today = datetime.now(timezone.utc)
                if not any(day in sentence for day in (
                        today.strftime("%B %d, %Y"), today.strftime("%d %B %Y"), today.date().isoformat())):
                    continue
            if (not 25 <= len(sentence) <= 450 or not sentence.endswith(".")
                    or re.search(r"[<>@]|https?://|\.\.\.|ignore previous", sentence, re.I)):
                continue
            words = set(re.findall("[a-z0-9]+", sentence.lower()))
            if not tokens or not all(t in words or t + "s" in words or
                                     (len(t) > 3 and t.endswith("s") and t[:-1] in words)
                                     for t in tokens):
                continue
            if causal and not re.search(
                    r"\b(?:because|due to|caused by|occurs? when|result(?:s|ing)? from|owing to|explained by)\b",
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
            if abbreviation:
                code = abbreviation[1].upper()
                phrase = re.match(r"(?:The )?([A-Za-z -]{4,65}?) \(" + code + r"\)", sentence)
                if not phrase:
                    phrase = re.match(code + r" \(([A-Za-z -]{4,65})\)", sentence)
                if not phrase or "".join(w[0] for w in phrase[1].split()).upper() != code:
                    continue
                sentence = f"{code} stands for {phrase[1]}."
            elif plan.topic.startswith("who "):
                # Require the asked-for verb to link the subject and object directly.
                verb = re.fullmatch(r"who (\w+ed) (?:the )?(.+)", plan.topic)
                if not verb:
                    continue
                target = re.escape(verb[2])
                person = r"[A-Z][\w'-]+(?: [A-Z][\w'-]+){1,4}"
                if not re.match(rf"^(?:{person} {verb[1]} (?:the )?(?i:{target})\b|"
                                rf"(?:The )?(?i:{target}) was {verb[1]} by {person}\b)", sentence):
                    continue
            matches.append((sentence, url, label))
    if not matches:
        raise missing
    for sentence, url, label in matches:
        brief = concise(sentence, tokens, causal)
        if brief:
            return f"{sentence} [1]\n[1] {label}.", [url], brief
    raise missing


def concise(sentence, tokens, causal):
    brief = plain_brief(sentence)
    if causal and brief != sentence:
        # Keep the source's causal qualifier when additional effects follow.
        cause = re.match(r"^([A-Za-z -]{2,30}) (?:is|are) [^,.;]{1,75}? "
                         r"(?:resulting from|caused by) (?:the )?([\w -]{3,40}?) "
                         r"(?:exerted|produced|generated|released) (?:primarily )?by ", sentence)
        if cause and all(t in cause[1].lower().split() for t in tokens):
            verb = "result" if cause[1].lower().endswith("s") else "results"
            brief = plain_brief(f"{cause[1]} {verb} in part from {cause[2]}.")
            if brief.startswith(cause[1]):
                return brief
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
            return None
    return brief
