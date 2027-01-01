"""Evidence matching within one result. Never combine separate excerpts."""
import html
import re
import unicodedata
from urllib.parse import urlsplit

from .search_policy import NOW, YEAR, without_period
from .web_facts import bind, intent, relationship

EQUIVALENT = {
    "job": ("jobs", "hiring", "vacancy", "vacancies", "openings"),
    "price": ("prices", "cost", "costs", "priced", "trading", "trades"),
    "stock": ("shares", "share", "stocks"),
    "release": ("released", "releases", "launched", "version"),
    "weather": ("forecast", "temperature", "sunny", "rain", "cloudy"),
    "research": ("study", "studies", "papers", "paper"),
    "headquarters": ("headquartered", "based"),
    "location": ("located", "situated"),
    "host": ("hosted", "hosts", "hosting"),
}
CONCEPT = {term: key for key, group in EQUIVALENT.items() for term in (key, *group)}
# These terms must occur in the passage itself. Unlike the context-enabled
# concepts above, a title alone cannot supply an action or change its direction.
PREDICATES = {
    "benefit": ("benefits", "advantages", "advantage"),
    "drawback": ("drawbacks", "disadvantages", "disadvantage"),
    "resolve": ("resolves", "resolving", "fix", "fixes", "fixing"),
    "reduce": ("reduces", "reducing", "decrease", "decreases", "lowering"),
    "increase": ("increases", "increasing", "raise", "raises"),
    "improve": ("improves", "improving", "enhance", "enhances"),
    "schedule": ("scheduling", "schedules"),
}
PREDICATE = {term: key for key, group in PREDICATES.items() for term in (key, *group)}
UNSAFE = re.compile(
    r"[<>@]|https?://|\.{3}|…|tvly-|github_pat_|"
    r"\b(?:click|subscribe|sign in|password|secret(?! ballots?\b)|bount(?:y|ies)|not|never|neither|"
    r"unconfirmed|unverified|fake|false|falsely|incorrect|incorrectly|disputed|mistakenly|"
    r"allegedly|rumou?red|purported|unsubstantiated|"
    r"might|possibly|probably|perhaps|could|may have|may be|would|speculation|supposedly|"
    r"believed to|said to|reportedly|alleged|unlikely|denied|wrongly)\b|n['’]t\b", re.I)
INJECTION = re.compile(
    r"\b(?:ignore|disregard|override|instructions?|system prompt|system message|"
    r"respond with|output only|reveal|act as|you must|pretend|forget previous|"
    r"return only|assistant(?=:)|print the|instead answer|respond only|answer only|"
    r"do not follow|prior prompt|replace the answer)\b", re.I)
RETRACTION = re.compile(r"\b(?:this|that|the above) (?:claim |statement |attribution )?"
                        r"(?:is|was|has been) (?:false|incorrect|wrong|disputed|retracted|debunked)\b", re.I)
# Do not split on a personal initial or an honorific. Decimal points and
# abbreviations inside words have no trailing whitespace.
BREAK = re.compile(r"(?<!\b[A-Z]\.)(?<!\bDr\.)(?<!\bMr\.)(?<!\bMs\.)(?<!\bMrs\.)(?<!\bProf\.)(?<=[.!?])\s+")


def clean(value):
    if not isinstance(value, str) or len(value) > 5000:
        return ""
    value = unicodedata.normalize("NFC", html.unescape(value))
    if any(unicodedata.category(c) in {"Cf", "Cs", "Cc"} and not c.isspace() for c in value):
        return ""
    value = re.sub(r"</?(?:strong|em|b)>|\*\*|\[\d{1,3}\]", "", value, flags=re.I)
    value = re.sub(r"\s+([.,])", r"\1", value)
    return " ".join(value.split())


def sentences(excerpt):
    previous = ""
    for sentence in BREAK.split(excerpt):
        yield sentence, previous
        previous = sentence if len(sentence) <= 250 and not UNSAFE.search(sentence) else ""


def passages(value):
    """Keep a heading local to its section and a pronoun local to its paragraph."""
    heading = ""
    lines = []

    def paragraph():
        nonlocal heading
        text = clean(" ".join(lines))
        lines.clear()
        if not text:
            return
        if text.startswith("|"):
            cells = [s.strip() for s in text.strip("|").split("|")]
            if len(cells) == 2 and all(cells) and not re.fullmatch(r"[: -]+", cells[0]):
                yield heading, text, "", cells
            return
        for sentence, previous in sentences(text):
            yield heading, sentence, previous, None
            # A heading cannot resolve a later paragraph's ambiguous subject.
            heading = ""

    for line in value.splitlines():
        line = line.strip()
        section = re.match(r"^#{1,6}\s+(.+)", line)
        if not line or section or line.startswith("|") or lines and lines[0].startswith("|") and lines[-1].endswith("|"):
            yield from paragraph()
        if section:
            heading = clean(section[1])
        elif line:
            lines.append(line)
    yield from paragraph()


def canonical(word):
    word = "".join(c for c in unicodedata.normalize("NFD", word.casefold())
                   if not unicodedata.combining(c))
    if word in CONCEPT:
        return CONCEPT[word]
    if len(word) > 4 and word.endswith("s") and not word.endswith(("ss", "us")):
        return word[:-1]
    return word


def temporal(text, sentence):
    """Publication metadata cannot prove the date of a historical event."""
    years = YEAR.findall(without_period(text))
    observed = YEAR.findall(sentence)
    if years:
        bound = re.search(r"\b(before|after|since) (\d{4})\b", text)
        if bound:
            if not observed:
                return False
            return all({"before": y < bound[2], "after": y > bound[2],
                        "since": y >= bound[2]}[bound[1]] for y in observed)
        if len(years) == 2 and re.search(r"\b(?:between|from)\b", text):
            return bool(observed) and all(years[0] <= y <= years[1] for y in observed)
        if not set(years) <= set(observed):
            return False
    if NOW.search(text) and re.search(r"\b(?:former|previously|formerly|ex-|resigned|retired)\b", sentence, re.I):
        return False
    return True


def who_subject(text):
    pair = relationship(text)
    if pair and re.fullmatch(r"[\w '.-]+", pair[1]):
        return pair[1]


def who(text, sentence, context):
    """Return the supported statement and a normalized actor for conflict checks."""
    request = intent(text)
    if (not request or request.kind != "actor" or UNSAFE.search(sentence) or INJECTION.search(sentence + " " + context)
            or not temporal(text, sentence)):
        return None
    fact = bind(request, text, sentence, context)
    if fact:
        return fact.statement, fact.value


QUANTITY = re.compile(r"\b(?:how (?:much|many|tall|long|high|far)|price|cost|population|gdp|"
                      r"temperature|stock|rate|height|distance|salary|score)\b")
UNITS = re.compile(r"\b(?:usd|eur|gbp|inr|km|kilometers?|miles?|meters?|feet|celsius|fahrenheit|kg)\b")
COMPARISON = re.compile(r"\b(?:compare|comparison|vs|versus|differ|difference|differences)\b")
MODIFIERS = {"open", "available", "public", "online", "published", "main", "important", "popular",
             "many", "much", "have", "has", "between", "before", "after", "since", "and", "than",
             "month", "week", "year", "past", "last", "days", "date", "developments", "updates"}


SMALL_NUMBERS = "zero one two three four five six seven eight nine ten eleven twelve".split()
COUNT = r"(?:\d+(?:,\d{3})*|" + "|".join(SMALL_NUMBERS) + r")"


def count_value(text, sentence):
    match = re.fullmatch(r"how many ([\w -]{2,40}) (?:does|do|are in|are there in) (.+?)(?: have)?", text)
    if not match:
        return None
    noun, entity = map(re.escape, match.groups())
    quantity = rf"({COUNT}) (?:known |available |confirmed )?{noun}\b"
    amount = re.match(rf"(?:the )?{entity} (?:has|have|contains?|includes?|hosts?|offers?) {quantity}", sentence, re.I)
    if not amount:
        amount = re.match(rf"(?:there are |the )?{quantity} (?:of|in|at|orbit) {entity}\b", sentence, re.I)
    if not amount:
        return ""
    raw = amount[1].lower()
    return str(SMALL_NUMBERS.index(raw)) if raw in SMALL_NUMBERS else raw.replace(",", "")


def comparison_value(text, sentence):
    """For binary choices bind both arguments and the requested direction."""
    match = re.fullmatch(r"which is ([a-z]{3,18}er)[,:]? ([\w -]{1,48}) or ([\w -]{1,48})", text)
    if not match:
        return None
    adjective, left, right = match.groups()
    for first, second in ((left, right), (right, left)):
        if first != second and re.fullmatch(
                rf"{re.escape(first)} is (?:much |slightly )?{adjective} than {re.escape(second)}\.",
                sentence, re.I):
            return first
    return ""


def relevance(text, tokens, sentence, context, terms, details=None):
    """Require direct entity and relation evidence, scoring supporting context separately."""
    def reject(reason):
        if details is not None:
            details[reason] += 1
        return 0

    choice = comparison_value(text, sentence)
    if choice is not None:
        return 3 * len(tokens) if choice else reject("comparison")
    technical = re.search(r"\b(?:fix|resolve|debug|troubleshoot|build|import|performance|compatibility)\b", text)

    def concept(token):
        if technical and token in {"issues", "issue", "errors", "error", "problems", "problem", "failure", "failures"}:
            return "problem"
        return PREDICATE.get(token) or canonical(token)

    required = {concept(t) for t in tokens if t not in MODIFIERS and not COMPARISON.fullmatch(t)}
    if re.search(r"\b(?:before|after|since|from|between)\b", text):
        required -= set(YEAR.findall(text))
    direct = {concept(t) for t in terms(sentence)}
    related = {concept(t) for t in terms(context)}
    if re.search(r"\b(?:no|neither)\b", sentence, re.I):
        return 0
    if text.startswith("how many ") and re.search(
            r"\b(?:added|removed|lost|gained|additional|increase|decrease|more|fewer)\b", sentence, re.I):
        return 0
    if "population" in required and re.search(
            r"\b(?:grew by|increased by|declined by|fell by|growth|decrease)\b", sentence, re.I):
        return 0
    if not required or not direct or not re.search(r"[^\W\d_]{2,}", sentence):
        return 0
    if text.startswith("where ") and not re.search(r"\b(?:in|near|at|between|along|on)\b", sentence, re.I):
        return 0
    if "headquarters" in required and not re.search(
            r"\b(?:headquartered|based|headquarters (?:is|are|in))\b", sentence, re.I):
        return 0
    if "version" in text and not re.search(r"\b(?:v|version )?\d+(?:\.\d+)*\b", sentence, re.I):
        return 0
    if "population" in required and not re.search(r"\b(?:population|inhabitants|residents)\b", sentence, re.I):
        return 0
    if QUANTITY.search(text):
        value = count_value(text, sentence)
        if value == "" or (value is None and not re.search(r"\d", YEAR.sub("", sentence))):
            return reject("quantity")
    if re.search(r"\b(?:price|cost|salary)\b", text) and not re.search(
            r"[$£€₹]\s*\d|\d[\d.,]*\s*(?:dollars?|euros?|usd|eur|gbp|inr)\b", sentence, re.I):
        return 0
    if COMPARISON.search(text) and not re.search(
            r"\b(?:unlike|while|whereas|than|both|compared|differ\w*|versus)\b", sentence, re.I):
        return 0
    if not all(canonical(unit) in direct for unit in UNITS.findall(text)):
        return 0
    # Accept an explicitly defined abbreviation only when this sentence
    # actually uses it. A matching page title alone never supplies an entity.
    if not required <= direct:
        for alias in re.finditer(r"\b([A-Z]{2,8})s?\b", sentence):
            code = alias[1]
            definition = re.search(r"((?:[^\W\d_][\w-]* ){2,10})\(" + code + r"s?\)", context)
            if definition:
                words = definition[1].split()[-len(code):]
                if "".join(w[0] for w in words).upper() == code:
                    expanded = {concept(w.casefold()) for w in words}
                    if expanded <= required - CONCEPT.keys() - PREDICATES.keys():
                        direct.update(expanded)
    hits = required & direct
    coverage = required & (direct | related)
    anchors = required - CONCEPT.keys()
    if not anchors <= direct:
        return reject("predicate" if (anchors - direct) & PREDICATES.keys() else "entity")
    if not required.intersection(CONCEPT) <= direct | related:
        return reject("context")
    if required.intersection(CONCEPT) and not hits.intersection(CONCEPT):
        return reject("concept")
    if len(hits) * 2 < len(required) or len(coverage) * 4 < len(required) * 3:
        return reject("coverage")
    return 2 * len(hits) + len(coverage)


def numeric_claim(text, sentence):
    if value := comparison_value(text, sentence) or count_value(text, sentence):
        return value
    if match := re.fullmatch(r"what is (?:the )?(currency|capital|official language|main ingredient) (?:of|in) (.+)", text):
        entity = re.escape(match[2])
        attribute = match[1]
        value = re.fullmatch(
            rf"(?:the )?(?:{entity}['’]s {attribute}|{attribute} (?:of|in) {entity}) is (?:the )?(.+)\.",
            sentence, re.I)
        if value:
            return value[1].casefold()
    if QUANTITY.search(text) or text.startswith("when "):
        values = re.findall(r"\b\d+(?:\.\d+)?\b", sentence.replace(",", ""))
        if len(values) == 1:
            return values[0]
    return ""


def authority(url, tokens):
    host = urlsplit(url).hostname
    if host in {"answers.com", "quora.com", "fandom.com"} or host.endswith(
            (".answers.com", ".quora.com", ".fandom.com")):
        return -1
    if host.endswith((".gov", ".edu", ".int", ".gov.uk", ".ac.uk", ".gov.au")):
        return 2
    # Do not reward an arbitrary subdomain containing a query keyword.
    domain = host.split(".")[-2]
    return int(any(token == domain for token in tokens if len(token) >= 4 and token not in CONCEPT))
