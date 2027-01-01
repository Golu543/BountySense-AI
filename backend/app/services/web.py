"""Public-topic search. Never connect to a result URL."""
from datetime import datetime, timedelta, timezone
import re

from .. import miner_trace
from . import reference, web_evidence, web_facts, web_updates, web_context
from .search_policy import (NOW, PERIOD, VOLATILE, YEAR, dated, passage_in_window,
                            safe_link, sensitive, window, without_period)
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


def topic_terms(text):
    """Separate question framing and date constraints from the subject."""
    text = without_period(text)
    text = re.sub(r"^how (?:do|can|should) (?:i|we|you) ", "how ", text)
    text = re.sub(r"^(?:what (?:are|is) )?(?:the )?(?:common|known) (?=.+ issues?\b)", "", text)
    text = re.sub(r"^(?:what (?:are|is) )?(?:the )?(?:latest |recent )?"
                  r"(?:advances|developments|updates|headlines|news) (?:on|in|about|for) ", "", text)
    text = re.sub(r"^what is (?:the )?(?:purpose|function|role) of ", "", text)
    return terms(text)


def news_topic(text):
    words = [w for w in topic_terms(text) if w not in {
        "new", "this", "week", "developments", "headlines", "updates"}]
    return " ".join(words)


def headlines(text):
    return bool(re.search(r"\b(?:news|developments|headlines|updates|new in)\b", text))


def eligible(text, keyed):
    if sensitive(text) or not topic_terms(text):
        return False
    if keyed:
        return True
    if needs_index(text) or text == "issues":
        return False
    if NOW.search(text) and headlines(text):
        return bool(news_topic(text)) and not re.search(r"\b(?:from|published by|written by)\b", text)
    if re.search(r"\b(?:current|latest|last)\b", without_period(text)):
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
    search = " ".join(topic_terms(plan.topic))
    if match := acronym(plan.topic):
        search = ('intitle:' if plan.category == "expansion" else '') + match[1].upper()
    if subject := web_evidence.who_subject(without_period(plan.topic)):
        search = 'intitle:"' + subject + '"'
    if " known as " in plan.topic:
        search = '"' + plan.topic.split(" known as ")[1] + '"'
    if plan.category == "phrase":
        phrase = web_evidence.who_subject(plan.topic) or " ".join(topic_terms(plan.topic))
        search = '"' + phrase + '"'
    params.update(generator="search", gsrsearch=search,
                  gsrnamespace=0, gsrlimit=4, exlimit=4, exchars=2000)
    return reference.API, params


def documents(plan, data, stats):
    rejected = stats["rejected"]
    if plan.category in ("tavily", "web"):
        limits = window(plan.topic, datetime.now(timezone.utc))
        rows = data if plan.category == "tavily" else data.get("web", {}).get("results", [])[:5]
    else:
        rows = sorted(data.get("query", {}).get("pages", []), key=lambda x: x["index"])[:4]
    # Tavily can discard individually malformed rows at the schema boundary.
    stats["results_returned"] = max(stats["results_returned"], len(rows))
    if not rows:
        rejected["empty_results"] += 1
    for index, row in enumerate(rows):
        if plan.category in ("tavily", "web"):
            if not isinstance(row, dict) or not safe_link(row.get("url")):
                rejected["citation"] += 1
                continue
            valid, stamp = dated(row, limits)
            if not valid:
                rejected["freshness"] += 1
                reason = "missing_date" if not (row.get("page_age") or row.get("published_date")) else (
                    "outside_window" if stamp else "invalid_date")
                stats["details"][reason] += 1
                continue
            if plan.category == "tavily":
                label = "Search excerpt via Tavily" + (" dated " + stamp if stamp else "")
                yield index, row["url"], row.get("title"), row["content"], label, stamp
                continue
            label = "Web search excerpt via Brave" + (" dated " + stamp if stamp else "")
            extra = row.get("extra_snippets")
            excerpts = [row.get("description"), *(extra[:5] if isinstance(extra, list) else [])]
            for excerpt in excerpts:
                yield index, row["url"], row.get("title"), excerpt, label, stamp
        else:
            rev = row.get("lastrevid")
            if (row.get("ns") != 0 or type(rev) is not int or rev < 1
                    or "disambiguation" in row.get("pageprops", {})):
                rejected["page"] += 1
                continue
            yield (index, f"https://en.wikipedia.org/w/index.php?oldid={rev}", row.get("title"), row.get("extract"),
                   "Wikipedia contributors, excerpt with normalized spacing, CC BY-SA 4.0 "
                   "https://creativecommons.org/licenses/by-sa/4.0/", "")


def evidence(plan, data, missing):
    if plan.category == "news":
        now = datetime.now(timezone.utc)
        _, start, end = window(plan.topic, now)
        cutoff = max(start or now, now - timedelta(days=7))
        phrase = news_topic(plan.topic)
        for article in data.get("articles", [])[:10]:
            link, title = article.get("url"), article.get("title", "")
            if not safe_link(link) or not isinstance(title, str):
                continue
            seen = datetime.strptime(article["seendate"], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
            brief = title.rstrip(".") + "."
            if (phrase and re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", title.lower())
                    and cutoff <= seen <= end and not web_evidence.INJECTION.search(title)
                    and not web_evidence.UNSAFE.search(title)
                    and len(title.split()) >= 5 and plain_brief(brief) == brief):
                return f'GDELT indexed this headline on {seen.date()} [1]: {title}', [link], brief
        raise missing
    tokens = topic_terms(plan.topic)
    stats = miner_trace.retrieval(plan.category)
    topic = without_period(plan.topic)
    request = web_facts.intent(topic)
    software = web_updates.release_query(topic)
    research = web_updates.research_query(topic)
    limits = window(plan.topic, datetime.now(timezone.utc))
    needs_date = plan.category in ("fulltext", "phrase", "expansion") and bool(NOW.search(plan.topic))
    check_period = needs_date or PERIOD.search(plan.topic)
    causal = plan.topic.startswith(("why ", "what causes "))
    abbreviation = acronym(plan.topic)
    if causal:
        tokens = [t for t in tokens if t not in ("occur", "happen")]
    if abbreviation:
        tokens = [abbreviation[1]]
    matches = {}
    claims = set()
    denials = []
    rejected = stats["rejected"]
    normalized = set()
    newest_release = ""
    for index, url, title, excerpt, label, stamp in documents(plan, data, stats):
        title = web_evidence.clean(title)
        cleaned = web_evidence.clean(excerpt)
        if not cleaned:
            rejected["empty_or_invalid_text"] += 1
            continue
        if web_evidence.INJECTION.search(title + " " + cleaned):
            rejected["instruction"] += 1
            continue
        if web_evidence.RETRACTION.search(cleaned):
            rejected["retracted"] += 1
            continue
        if web_evidence.UNSAFE.search(title):
            title = ""
        normalized.add(index)
        stats["results_normalized"] = len(normalized)
        passages = list(web_evidence.passages(excerpt))
        # A result title can scope only the opening passage of unsectioned text.
        if passages and not re.search(r"(?m)^\s*#{1,6}\s", excerpt):
            _, first, previous, cells = passages[0]
            passages[0] = title, first, previous, cells
        if software:
            if re.search(r"\b(?:withdrawn|yanked|not (?:yet )?(?:released|available)|cancelled)\b", cleaned, re.I):
                rejected["withdrawn"] += 1
                continue
            # Titles and Markdown release headings are individually attributable.
            labels = dict.fromkeys([title, *(p[0] for p in passages)])
            passages.extend(("", t, "", None) for t in labels if t)
        publication = web_updates.publication(research, title, cleaned, terms) if research else None
        if publication:
            passages.append(("", title, "", None))
        for heading, sentence, context, cells in passages:
            stats["candidate_sentences"] += 1
            if not 8 <= len(sentence) <= 450 or sentence.endswith(("?", "!")):
                rejected["fragment"] += 1
                continue
            if web_evidence.UNSAFE.search(sentence) or web_evidence.UNSAFE.search(heading):
                if request and web_facts.disputes(request, sentence):
                    denials.append(sentence.casefold())
                rejected["unsafe_or_uncertain"] += 1
                continue
            term = web_facts.tenure(request, topic, sentence) if not cells else None
            if not term and not web_evidence.temporal(plan.topic, sentence):
                stats["details"]["year_or_tense"] += 1
                rejected["date"] += 1
                continue
            if check_period and not passage_in_window(sentence, limits, require_date=needs_date):
                rejected["date"] += 1
                stats["details"]["passage_date"] += 1
                continue

            hint = plan.category == "tavily" and data[index].get("_hint") == sentence
            if not (request or software or research or cells):
                sentence = web_context.expand(topic, sentence, heading, context, tokens, terms)
            if cells and not request:
                rejected["table"] += 1
                continue
            if software or request or (publication and sentence == title):
                if software:
                    fact = web_updates.release(software, sentence, url)
                elif request:
                    if cells:
                        fact = web_facts.table_fact(request, heading, cells)
                    else:
                        fact = term or web_facts.bind(request, topic, sentence, context, heading)
                else:
                    fact = publication
                if not fact:
                    rejected["release" if software else "relationship"] += 1
                    continue
                sentence = fact.statement.removesuffix(".") + "."
                claim = fact.value
                score = fact.strength
                brief = plain_brief(sentence)
                if brief != sentence:
                    brief = fact.short if plain_brief(fact.short) == fact.short else None
            else:
                score = web_evidence.relevance(topic, tokens, sentence, title + "\n" + context,
                                               terms, stats["details"])
                if not score:
                    rejected["relevance"] += 1
                    continue
                if not sentence.endswith("."):
                    rejected["fragment"] += 1
                    continue
                sentence = general_sentence(plan.topic, sentence, tokens, causal, abbreviation)
                if not sentence:
                    rejected["predicate"] += 1
                    continue
                claim = web_evidence.numeric_claim(plan.topic, sentence)
                brief = concise(sentence, tokens, causal)

            # Different dated software announcements describe successive releases.
            # Within the newest day, incompatible versions still fail closed.
            if software:
                if not stamp or stamp < newest_release:
                    rejected["superseded_or_undated"] += 1
                    continue
                if stamp > newest_release:
                    newest_release = stamp
                    matches.clear()
                    claims.clear()
            # A conflicting assertion matters even when it cannot fit a brief.
            if claim:
                claims.add(claim)
            if not brief:
                rejected["brief"] += 1
                continue
            rank = (score, web_evidence.authority(url, tokens), brief == sentence, hint)
            if url not in matches or rank > matches[url][0]:
                matches[url] = rank, sentence, label, brief
    individuals = {person for claim in claims for person in (claim if isinstance(claim, frozenset) else [claim])}
    if not web_facts.consistent(claims, request) or any(
            person in denial for person in individuals for denial in denials):
        rejected["conflict"] += 1
        raise Conflict
    if not matches:
        raise missing
    stats["evidence_accepted"] = len(matches)
    url = max(matches, key=lambda u: matches[u][0])
    _, sentence, label, brief = matches[url]
    return f"{sentence} [1]\n[1] {label}.", [url], brief


def general_sentence(topic, sentence, tokens, causal, abbreviation):
    if causal and not re.search(
            r"\b(?:because|due to|caused by|occurs? when|result(?:s|ing)? from|owing to|explained by)\b",
            sentence, re.I):
        return None
    if (re.match(r"how (?:do|does|did|can|is|are|to|should) ", topic)
            and not web_evidence.COMPARISON.search(topic) and not re.search(
            r"\b(?:by (?!the (?:band|author))|using|through|process|converts?|transfers?|removes?)"
            r"|^to [^,]{3,90}, (?:use|run|open|select|install|add|set|choose|enable|check)\b",
            sentence, re.I)):
        return None
    purpose = re.fullmatch(r"what is (?:the )?(?:purpose|function|role) of (?:the |an? )?(.+)", topic)
    if purpose and not re.match(
            rf"(?:the |an? )?{re.escape(purpose[1])} (?:is (?:used|designed) (?:for|to)|"
            r"helps|allows|enables|uses|provides|serves|converts|transfers|indicates|measures|prevents|protects)\b",
            sentence, re.I):
        return None
    if topic.startswith("which ") and len(tokens) == 2:
        noun, adjective = tokens
        if adjective.endswith("est") and not re.search(
                rf"\b{adjective} {noun}\b|\b{noun} is the {adjective}\b", sentence, re.I):
            return None
    if topic.startswith("how ") and " generate " in topic:
        subject = topic.split(" generate ")[0].split(" ", 2)[-1].removeprefix("a ")
        if not re.match(r"(?:an? |the )?" + re.escape(subject) + r"\b", sentence, re.I):
            return None
    if " known as " in topic and not re.search(r"\b(?:known|called|nicknamed|dubbed)\b", sentence, re.I):
        return None
    if (topic.startswith("when ") or " date " in topic) and not YEAR.search(sentence):
        return None
    if abbreviation:
        code = abbreviation[1].upper()
        phrase = re.match(r"(?:The )?([A-Za-z -]{4,65}?) \(" + code + r"\)", sentence)
        if not phrase:
            phrase = re.match(code + r" \(([A-Za-z -]{4,65})\)", sentence)
        if not phrase or "".join(w[0] for w in phrase[1].split()).upper() != code:
            return None
        sentence = f"{code} stands for {phrase[1]}."
    return sentence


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
