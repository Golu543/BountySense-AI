"""Public-topic search. Never connect to a result URL."""
from datetime import datetime, timedelta, timezone
import re

from . import reference, web_evidence
from .search_policy import NOW, VOLATILE, YEAR, dated, safe_link, sensitive, window
from .telegraph import plain_brief

BRAVE = "https://api.search.brave.com/res/v1/web/search"
NEWS = "https://api.gdeltproject.org/api/v2/doc/doc"
QUAKES = {mag: f"https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/{mag}_day.geojson"
          for mag in ("2.5", "4.5", "all")}
STOP = set(("a an the of for by to is was are were with at in from on as it its that known "
            "about do does did how why what where when who which tell explain describe search "
            "find stand work works now today latest current recent news causes generate "
            "can could would please give show list me any currently recently yesterday tomorrow "
            "information details regarding provide report reports most this during").split())
LISTINGS = re.compile(r"\b(?:jobs?|gigs?|hiring|vacancies|salaries|salary|paid|openings?)\b")
PRODUCT = re.compile(r"\b(?:versions?|releases?|packages?|commits?|papers?|studies)\b")
RELATION = re.compile(r"\b(?:author|creator|founder|writer|inventor|director|president|head|leader|"
                      r"mayor|minister|chair|owner|designer|winner|ceo|chief executive) of\b")


class Conflict(Exception):
    """The same specific relationship has incompatible reported values."""


def needs_index(text):
    """Keyless encyclopedias cannot verify live quotes, forecasts or listings."""
    if PRODUCT.search(text) and re.search(r"\b(?:since|except|without|before|after)\b", text):
        return True
    if YEAR.search(text) and not NOW.search(text):
        return False
    if not NOW.search(text) and text.startswith(("how ", "why ", "define ", "explain ")):
        return False
    return bool(VOLATILE.search(text) or LISTINGS.search(text)
                or re.search(r"\b(?:stock|stocks|prices?|quotes?|rates? decision)\b", text)
                or PRODUCT.search(text) and NOW.search(text))


def general(text):
    relation = web_evidence.relationship(text)
    return bool(NOW.search(text) or needs_index(text) or RELATION.search(text)
                or (relation and relation[0])
                or YEAR.search(text) or acronym(text) or PRODUCT.search(text))


def news_topic(text):
    words = [w for w in terms(text) if w not in {
        "new", "this", "week", "developments", "headlines", "updates"}]
    return " ".join(words)


def headlines(text):
    return bool(re.search(r"\b(?:news|developments|headlines|updates|new in)\b", text))


def eligible(text, keyed):
    if sensitive(text) or not terms(text):
        return False
    if keyed:
        return True
    if needs_index(text) or text == "issues":
        return False
    if NOW.search(text) and headlines(text):
        return bool(news_topic(text)) and not re.search(r"\b(?:from|published by|written by)\b", text)
    if re.search(r"\b(?:current|latest|last)\b", text):
        # Offices and competitions need an entity, not just a generic noun.
        return len(terms(text)) > 1 and not re.search(r"\b(?:last (?:\w+ )?(?:tournament|match)|decision)$", text)
    return True


def acronym(text):
    return re.fullmatch(r"(?:what does |what is the (?:full form|meaning) of |expand )"
                        r"([a-z0-9]{2,10})(?: stand for| mean)?", text)


def terms(text):
    return [w for w in re.findall(r"[^\W_]+(?:\+\+|#)?", text.casefold()) if w not in STOP]


def request(plan):
    if plan.category == "quakes":
        return QUAKES[plan.topic], {}
    if plan.category == "news":
        return NEWS, dict(query='"' + news_topic(plan.topic) + '" sourcelang:english',
                          mode="artlist", maxrecords=10, timespan="7d", format="json", sort="datedesc")
    if plan.category == "web":
        body = dict(q=plan.topic, count=5, text_decorations=False, extra_snippets=True)
        freshness, _, _ = window(plan.topic, datetime.now(timezone.utc))
        if freshness:
            body["freshness"] = freshness
        return BRAVE, body
    params = reference.parameters("")
    del params["titles"]
    search = " ".join(terms(plan.topic))
    if match := acronym(plan.topic):
        search = ('intitle:' if plan.category == "expansion" else '') + match[1].upper()
    if subject := web_evidence.who_subject(plan.topic):
        search = 'intitle:"' + subject + '"'
    if " known as " in plan.topic:
        search = '"' + plan.topic.split(" known as ")[1] + '"'
    if plan.category == "phrase":
        search = '"' + " ".join(terms(plan.topic)) + '"'
    params.update(generator="search", gsrsearch=search,
                  gsrnamespace=0, gsrlimit=4, exlimit=4, exchars=2000)
    return reference.API, params


def documents(plan, data):
    if plan.category == "tavily":
        limits = window(plan.topic, datetime.now(timezone.utc))
        for row in data:
            if not safe_link(row["url"]):
                continue
            valid, stamp = dated(row, limits)
            if valid:
                label = "Search excerpt via Tavily" + (" dated " + stamp if stamp else "")
                yield row["url"], row.get("title"), row["content"], label
    elif plan.category == "web":
        limits = window(plan.topic, datetime.now(timezone.utc))
        for row in data.get("web", {}).get("results", [])[:5]:
            if not isinstance(row, dict) or not safe_link(row.get("url")):
                continue
            valid, stamp = dated(row, limits)
            if not valid:
                continue
            label = "Web search excerpt via Brave" + (" dated " + stamp if stamp else "")
            extra = row.get("extra_snippets")
            excerpts = [row.get("description"), *(extra[:5] if isinstance(extra, list) else [])]
            for excerpt in excerpts:
                yield row["url"], row.get("title"), excerpt, label
    else:
        for row in sorted(data.get("query", {}).get("pages", []), key=lambda x: x["index"])[:4]:
            rev = row.get("lastrevid")
            if (row.get("ns") != 0 or type(rev) is not int or rev < 1
                    or "disambiguation" in row.get("pageprops", {})):
                continue
            yield (f"https://en.wikipedia.org/w/index.php?oldid={rev}", row.get("title"), row.get("extract"),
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
                    and not web_evidence.UNSAFE.search(title)
                    and len(title.split()) >= 5 and plain_brief(brief) == brief):
                return f'GDELT indexed this headline on {seen.date()} [1]: {title}', [link], brief
        raise missing
    tokens = terms(plan.topic)
    matches = []
    claims = set()
    relationship = web_evidence.relationship(plan.topic)
    causal = plan.topic.startswith(("why ", "what causes "))
    abbreviation = acronym(plan.topic)
    if causal:
        tokens = [t for t in tokens if t not in ("occur", "happen")]
    if abbreviation:
        tokens = [abbreviation[1]]
    for url, title, excerpt, label in documents(plan, data):
        title = web_evidence.clean(title)
        cleaned = web_evidence.clean(excerpt)
        if web_evidence.INJECTION.search(title + " " + cleaned):
            continue
        if web_evidence.UNSAFE.search(title):
            title = ""
        previous = ""
        for sentence in re.split(r"(?<!\b[A-Z]\.)(?<=[.!?])\s+", cleaned):
            context = previous
            previous = sentence if len(sentence) <= 250 and not web_evidence.UNSAFE.search(sentence) else ""
            if plan.category == "fulltext" and NOW.search(plan.topic):
                # Page edits alone cannot establish when the event occurred.
                today = datetime.now(timezone.utc)
                if not any(day in sentence for day in (
                        today.strftime("%B %d, %Y"), today.strftime("%d %B %Y"), today.date().isoformat())):
                    continue
            if (not 8 <= len(sentence) <= 450 or not sentence.endswith(".")
                    or web_evidence.UNSAFE.search(sentence) or not web_evidence.temporal(plan.topic, sentence)):
                continue
            score = web_evidence.relevance(plan.topic, tokens, sentence, title + " " + context, terms)
            claim = web_evidence.numeric_claim(plan.topic, sentence)
            if plan.topic.startswith("who ") or relationship:
                bound = web_evidence.who(plan.topic, sentence, context)
                if not bound:
                    continue
                sentence, claim = bound
                score = max(1, score)
            if not score:
                continue
            if causal and not re.search(
                    r"\b(?:because|due to|caused by|occurs? when|result(?:s|ing)? from|owing to|explained by)\b",
                    sentence, re.I):
                continue
            if re.match(r"how (?:do|does|did|can|is|are) ", plan.topic) and not re.search(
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
            if (plan.topic.startswith("when ") or " date " in plan.topic) and not YEAR.search(sentence):
                continue
            if abbreviation:
                code = abbreviation[1].upper()
                phrase = re.match(r"(?:The )?([A-Za-z -]{4,65}?) \(" + code + r"\)", sentence)
                if not phrase:
                    phrase = re.match(code + r" \(([A-Za-z -]{4,65})\)", sentence)
                if not phrase or "".join(w[0] for w in phrase[1].split()).upper() != code:
                    continue
                sentence = f"{code} stands for {phrase[1]}."
            if claim:
                claims.add(claim)
            matches.append((score + web_evidence.authority(url, tokens), sentence, url, label))
    if len(claims) > 1:
        raise Conflict
    for _, sentence, url, label in sorted(matches, key=lambda m: m[0], reverse=True):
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
