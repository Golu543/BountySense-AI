"""Evidence matching within one result. Never combine separate excerpts."""
import html
import re
import unicodedata
from urllib.parse import urlsplit

from .search_policy import NOW, YEAR

# Equivalent relationship words are evaluated separately from the entity.
ROLES = {
    "author": ("wrote", "written", "authored", "writer"),
    "founder": ("founded", "co-founded", "established"),
    "creator": ("created", "developed"),
    "director": ("directed",),
    "inventor": ("invented",),
    "designer": ("designed",),
    "composer": ("composed",),
    "owner": ("owns", "owned"),
    "winner": ("won",),
    "leader": ("leads", "led", "heads"),
    "ceo": ("chief executive officer", "chief executive"),
}
ALIASES = {name: key for key, family in ROLES.items() for name in (key, *family)}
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
UNSAFE = re.compile(r"[<>@]|https?://|\.{3}|…|ignore\b|system prompt|instructions?|"
                    r"\b(?:disregard|override|pretend|respond with|output only|click|subscribe|sign in|"
                    r"assistant|password|secret|tvly-|github_pat_|bount(?:y|ies))\b|"
                    r"\b(?:not|never|unconfirmed|allegedly|rumou?red|might|possibly)\b", re.I)
NAME = r"(?P<actor>[A-ZÀ-Þ][\w'’-]+(?: (?:[A-ZÀ-Þ][\w'’-]+|de|van|von|da)){0,5})"
INJECTION = re.compile(r"\b(?:ignore|disregard|override|instructions?|system prompt|"
                       r"respond with|output only|reveal|act as|you must)\b", re.I)


def clean(value):
    if not isinstance(value, str) or len(value) > 5000:
        return ""
    value = html.unescape(value)
    return " ".join(re.sub(r"</?(?:strong|em|b)>", "", value, flags=re.I).split())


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
    years = YEAR.findall(text)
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


def relationship(text):
    query = " ".join(re.sub(r"\b(?:currently|current|today|now|right now)\b", "", text).split())
    query = re.sub(r" (?:in|since|before|after) \d{4}$", "", query)
    role = re.fullmatch(r"(?:who (?:is|was|serves as)|name|identify) (?:the )?([\w -]{2,38}?) "
                        r"(?:of|at|for) (?:the )?(.+)", query)
    if role:
        return role.groups()
    if match := re.fullmatch(r"who (?:is|was) (.+?)'s ([\w -]+)", query):
        return match[2], match[1]
    if match := re.fullmatch(r"who (?!is |was )([\w-]+) (?:the )?(.+)", query):
        return match.groups()
    if match := re.fullmatch(r"who (?:is|was) (.+)", query):
        return "", match[1]


def who_subject(text):
    pair = relationship(text)
    if pair and re.fullmatch(r"[\w '.-]+", pair[1]):
        return pair[1]


def who(text, sentence, context):
    """Bind the requested subject to an explicit role, active or passive verb."""
    pair = relationship(text)
    if not pair:
        return None
    relation, subject = pair
    target = rf"(?i:(?:the )?{re.escape(subject)})(?![\w-])"
    if not relation:
        return (sentence, "") if re.match(target + r" (?:is|was) ", sentence) else None
    key = ALIASES.get(relation, relation)
    forms = "|".join(re.escape(w) for w in (key, *ROLES.get(key, ())))
    verb = rf"(?i:{forms})"
    if re.search(r"\b(?:former|late|acting|interim|candidate|deputy|vice|assistant|next)\b", sentence, re.I):
        return None
    lasting = {"founder", "author", "composer", "designer", "inventor", "creator", "winner"}
    if (key not in lasting and re.search(r"\b(?:is|serves|leads|owns|heads)\b", text)
            and re.search(r"\b(?:was|were|served|stepped down|until|will be)\b", sentence, re.I)):
        return None
    if sentence.startswith(("It is ", "It was ")):
        previous = re.match(target + r"(?= (?:is|was) )", context)
        if not previous:
            return None
        sentence = previous[0] + sentence[2:]
    patterns = [
        rf"{NAME} (?:is |was |serves as |served as )?(?:the )?(?:currently )?{verb} (?:of |at |for )?{target}",
        rf"{target} (?:is|was|has been) {verb} by {NAME}",
        rf"{target}(?:'s|’s) {verb} (?:is|was) {NAME}",
        rf"(?i:the )?{verb} (?:of|at|for) {target} (?:is|was) {NAME}",
    ]
    if key == "author":
        patterns.append(rf"{target} is an? [\w' -]{{0,45}}(?:novel|book|poem|play) by "
                        rf"(?:the [\w-]+ (?:author|writer|novelist) )?{NAME}")
    if key in ("author", "director", "founder", "creator", "designer"):
        patterns.append(rf"{target} is an? [\w' -]{{0,45}}(?:film|novel|company|game|series) "
                        rf"(?:written and )?{verb} by {NAME}")
    for pattern in patterns:
        match = re.match(pattern + r"(?=[.,]|$| (?:in|on|since|from|and) )", sentence)
        if match:
            if len(sentence) > 80 and sentence[match.end():].startswith(", published in "):
                sentence = match[0] + "."
            return sentence, match["actor"].casefold()
    return None


QUANTITY = re.compile(r"\b(?:how (?:much|many|tall|long|high|far)|price|cost|population|gdp|"
                      r"temperature|stock|rate|height|distance|salary|score)\b")
UNITS = re.compile(r"\b(?:usd|eur|gbp|inr|km|kilometers?|miles?|meters?|feet|celsius|fahrenheit|kg)\b")
COMPARISON = re.compile(r"\b(?:compare|comparison|vs|versus|differ|difference|differences)\b")
MODIFIERS = {"open", "available", "public", "online", "published", "main", "important", "popular",
             "many", "much", "have", "has", "between", "before", "after", "since", "and", "than",
             "month", "week", "year", "past", "last", "days", "date"}


def relevance(text, tokens, sentence, context, terms):
    """Require direct entity and relation evidence, scoring supporting context separately."""
    required = {canonical(t) for t in tokens if t not in MODIFIERS and not COMPARISON.fullmatch(t)}
    if re.search(r"\b(?:before|after|since|from|between)\b", text):
        required -= set(YEAR.findall(text))
    direct = {canonical(t) for t in terms(sentence)}
    related = {canonical(t) for t in terms(context)}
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
    if QUANTITY.search(text) and not re.search(r"\d", YEAR.sub("", sentence)):
        return 0
    if re.search(r"\b(?:price|cost|salary)\b", text) and not re.search(
            r"[$£€₹]\s*\d|\d[\d.,]*\s*(?:dollars?|euros?|usd|eur|gbp|inr)\b", sentence, re.I):
        return 0
    if COMPARISON.search(text) and not re.search(
            r"\b(?:unlike|while|whereas|than|both|compared|differ\w*|versus)\b", sentence, re.I):
        return 0
    if not all(canonical(unit) in direct for unit in UNITS.findall(text)):
        return 0
    hits = required & direct
    coverage = required & (direct | related)
    if len(hits) * 2 < len(required) or len(coverage) * 4 < len(required) * 3:
        return 0
    anchors = required - CONCEPT.keys()
    if not anchors <= direct or not required.intersection(CONCEPT) <= direct | related:
        return 0
    if required.intersection(CONCEPT) and not hits.intersection(CONCEPT):
        return 0
    return 2 * len(hits) + len(coverage)


def numeric_claim(text, sentence):
    if QUANTITY.search(text) or text.startswith("when "):
        values = re.findall(r"\b\d+(?:\.\d+)?\b", sentence.replace(",", ""))
        if len(values) == 1:
            return values[0]
    return ""


def authority(url, tokens):
    host = urlsplit(url).hostname
    return 2 if host.endswith((".gov", ".edu", ".int")) or any(
        token in host.split(".") for token in tokens if len(token) >= 4 and token not in CONCEPT) else 0
