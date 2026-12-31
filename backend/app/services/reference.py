"""English Wikipedia introductions via MediaWiki TextExtracts. No user URLs."""
import re

from . import facts

API = "https://en.wikipedia.org/w/api.php"
UNSAFE = re.compile(
    r"\b(?:my|our|private|personal|address|email|phone|confidential|login|credit card|"
    r"current|latest|today|now|live|recent|yesterday|tomorrow|weather|price|forecast|"
    r"capital of|income group|package|papers|studies|version of|ignore|instructions)\b|\d{6}", re.I)


def subject(query):
    if not UNSAFE.search(query):
        return facts.parse(query)


def parameters(topic):
    return dict(action="query", format="json", formatversion=2, redirects=1,
                prop="extracts|pageprops|info", exintro=1, explaintext=1,
                ppprop="disambiguation|wikibase-shortdesc", titles=topic)


def introduction(topic, data, missing, unsupported, intent, *, fallback=False):
    result = data["query"]
    page, = result["pages"]
    if "missing" in page or "invalid" in page or page["ns"] != 0:
        raise missing
    if "disambiguation" in page.get("pageprops", {}):
        raise unsupported("Ambiguous subject. Include the field or full article title.")
    expected = topic
    for redirect in result.get("redirects", []):
        if redirect["from"].casefold() != expected.casefold() or "tofragment" in redirect:
            raise missing
        expected = redirect["to"]
    title = page["title"]
    revision = page["lastrevid"]
    if (type(revision) is not int or revision <= 0 or type(page["pageid"]) is not int
            or page["pageid"] <= 0 or "://" in title or not isinstance(page.get("extract"), str)):
        raise ValueError
    if title.casefold() != expected.casefold() or not page["extract"].strip():
        raise missing
    lines = page["extract"].strip().splitlines()
    description = page.get("pageprops", {}).get("wikibase-shortdesc", "")
    kind = facts.classify(description, lines[0])
    excerpt = lines[:1] if intent in ("overview", "person") else lines[:4]
    paragraph = " ".join(" ".join(excerpt).split())
    if not paragraph or "may refer to" in paragraph.lower():
        raise missing
    if len(paragraph) > 1400:
        paragraph = paragraph[:1399].rsplit(" ", 1)[0] + "..."
    if not facts.supported(intent, kind, paragraph, title):
        if intent in ("headquarters", "founded") or fallback:
            raise missing
        raise unsupported("Subject or requested fact unclear. Specify the full name and context.")
    source = f"https://en.wikipedia.org/w/index.php?oldid={revision}"
    answer = (f"{paragraph}\n[1] Wikipedia contributors, {title} (introductory excerpt, "
              "whitespace normalized, CC BY-SA 4.0 https://creativecommons.org/licenses/by-sa/4.0/).")
    if intent in ("height", "length", "moons"):
        answer += "\nSource-reported quantity. Counts and measurement conventions may vary."
    return answer, [source], concise_fact(title, intent, paragraph, description)


def concise_fact(title, intent, paragraph, description):
    """Condense only after subject and relationship validation."""
    label = title.split(" (", 1)[0]
    first = re.split(r"(?<=[.!?])\s", paragraph, maxsplit=1)[0]
    if intent == "moons":
        planet = label[9:]
        count = re.search(facts.COUNT, first, re.I)
        if count:
            fact = f"{planet} has {count[0].lower()}"
            names = re.fullmatch(r"The .+? moons of " + re.escape(planet)
                                 + r" are ([A-Z][\w-]+ and [A-Z][\w-]+)\.", first)
            if names and len(fact + names[1]) <= 77:
                return f"{fact}, {names[1]}."
            return fact + "."
    if intent in ("location", "headquarters"):
        border = re.search(r"\bon the border (?:of|between) ([A-Z][\w-]+ and [A-Z][\w-]+)\.", first)
        if border and intent == "location":
            return f"{label} is on the border of {border[1]}."
        match = re.search(r"\bin (?:the [A-Z][\w-]*(?: [A-Z][\w-]*)* of )?"
                          r"((?:(?:northern|southern|eastern|western|central) )?"
                          r"[A-Z][\w-]*(?: [A-Z][\w-]*)*)(?=[.,]| on | at |$)", first)
        if match:
            verb = "is headquartered" if intent == "headquarters" else "is"
            return f"{label} {verb} in {match[1]}."
    if intent in ("birth", "death", "start", "end"):
        span = re.search(facts.RANGE, paragraph[:400])
        if span:
            dates = re.findall(facts.DATE, span[0])
            verb = {"birth": "was born", "death": "died", "start": "began", "end": "ended"}[intent]
            day = dates[int(intent in ("death", "end"))]
            day = day.split(" [")[0]
            return f"{label} {verb} {'in' if day.isdigit() else 'on'} {day}."
        verb = {"birth": "born", "death": "died"}.get(intent)
        if verb and (found := re.search(r"\b" + verb + facts.ON_DATE, first, re.I)):
            day = re.search(facts.DATE, found[0])[0].split(" [")[0]
            return f"{label} {'was born' if intent == 'birth' else 'died'} {'in' if day.isdigit() else 'on'} {day}."
    if intent == "built":
        match = re.search(r"\bConstruction of (?:the )?" + re.escape(label)
                          + r" (?:began|started|was commenced)[^.]*? on (" + facts.DATE + ")", paragraph, re.I)
        if match:
            return f"Construction of {label} began on {match[1]}."
    if intent in ("length", "height"):
        match = re.search(facts.DISTANCE + r"(?: \([^)]{1,55}\))? (?:high|tall|long|above sea level)\b",
                          paragraph, re.I)
        if match:
            value = re.sub(r" \([^)]*\)", "", match[0])
            return f"{label} is {value}."
    if intent in ("overview", "person"):
        compact = re.sub(r" \([^()]{1,130}\)", "", first)
        if len(compact) <= 80 and compact.endswith("."):
            return compact
        definition = re.match(r"(?:In [\w ]+, )?((?:[Aa]n? |[Tt]he )?" + re.escape(label)
                              + r" (?:is|was|are) (?:an? )?[\w -]{3,42}) (?:that|which) ", compact, re.I)
        if definition and not re.search(r"\b(?:not|never|only)\b", compact, re.I):
            action = re.match(r"([a-z]+s [a-z ]{2,30}?) (?:written|used|created|found) ", compact[definition.end():])
            if action and len(definition[1] + action[1]) <= 72:
                clause = definition[1] + " that " + action[1]
                return clause[0].upper() + clause[1:] + "."
            clause = definition[1]
            return clause[0].upper() + clause[1:] + "."
    if len(first) <= 80 and first.endswith("."):
        return first
    if intent in ("person", "overview") and description:
        short = re.sub(r" \([^()]+\)$", "", description)
        if len(short) > 2 and short.lower() not in ("none", "wikimedia disambiguation page"):
            return f"{label} is described as {short.rstrip('.')}."
    return "The cited excerpt gives more detail than fits in one sentence."
