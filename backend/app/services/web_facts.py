"""Bind a question to one assertion in a single normalized search excerpt."""
from dataclasses import dataclass
import re
import unicodedata

from .search_policy import YEAR

# Keep inflections separate. "X designed Y" and "X was designed by Y"
# use opposite argument orders, even though the same verb occurs in both.
# Each row contains role nouns, active predicates and passive participles.
ROLES = {
    "designer": ("designer|architect", "designed", "designed"),
    "author": ("author|writer", "wrote|authored|penned", "written|authored|penned"),
    "founder": ("founder|co-founder", "founded|co-founded|established", "founded|co-founded|established"),
    "inventor": ("inventor", "invented", "invented"),
    "creator": ("creator|developer", "created|developed", "created|developed"),
    "director": ("director", "directed", "directed"),
    "composer": ("composer", "composed", "composed"),
    "builder": ("builder", "built|constructed", "built|constructed"),
    "painter": ("painter", "painted", "painted"),
    "discoverer": ("discoverer", "discovered", "discovered"),
    "producer": ("producer", "produced", "produced"),
    "translator": ("translator", "translated", "translated"),
    "owner": ("owner", "owns|owned", "owned"),
    "leader": ("leader|head", "leads|led|heads", "led"),
    "winner": ("winner", "won", "won"),
    "ceo": ("ceo|chief executive officer|chief executive", "", ""),
    "president": ("president", "", ""),
    "chair": ("chair|chairperson|chairman", "", ""),
    "prime minister": ("prime minister", "", ""),
    "mayor": ("mayor", "", ""),
}
ALIASES = {word: key for key, forms in ROLES.items() for group in forms for word in group.split("|") if word}
PLACES = {
    "headquarters": r"(?:is (?:headquartered|based)|has its headquarters|has its head office) in",
    "location": r"(?:is(?: located| situated)?|lies|stands|sits) (?:in|near|on|along|at)",
    "venue": r"(?:was held|took place|occurred) (?:in|at)",
}
EVENTS = {
    "begin|start": "began|started|broke out|commenced",
    "end|conclude": "ended|concluded|came to an end",
    "occur|take place|happen|held": "occurred|took place|happened|was held",
    "founded|established": "was founded|was established|was incorporated",
    "created": "was created",
    "designed": "was designed",
    "invented": "was invented",
    "written": "was written",
    "built|constructed": "was built|was constructed",
    "opened|open": "opened|was opened",
    "born": "was born",
    "die": "died",
    "released|launched": "was released|was launched",
}


def relationship(text):
    text = text.lower().rstrip("?.! ").replace("’", "'")
    query = " ".join(re.sub(r"\b(?:currently|current|today|now|right now)\b", "", text).split())
    query = re.sub(r" (?:in|since|before|after) \d{4}$", "", query)
    passive = re.fullmatch(r"who (?:is|was|were) (?:the )?(.+?) ([\w-]+) by", query)
    if passive:
        return passive[2], passive[1]
    role = re.fullmatch(r"(?:who (?:is|was|serves as)|name|identify) (?:the )?([\w -]{2,38}?) "
                        r"(?:of|at|for|behind) (?:the )?(.+)", query)
    if role:
        return role.groups()
    if match := re.fullmatch(r"who (?:is|was) (.+?)'s ([\w -]+)", query):
        return match[2], match[1]
    if match := re.fullmatch(r"(?:who|which (?:architect|author|inventor|person|company)) "
                            r"(?!is |was )([\w-]+) (?:the )?(.+)", query):
        return match.groups()
    if match := re.fullmatch(r"who (?:is|was) (?:the )?(.+)", query):
        return "", match[1]


@dataclass(frozen=True)
class Intent:
    kind: str
    subject: str
    predicate: str


def intent(text):
    if pair := relationship(text):
        return Intent("actor", pair[1], ALIASES.get(pair[0], pair[0]))
    event_place = re.fullmatch(r"where (?:was|did) (?:the )?(.+?) (?:held|take place|occur)", text)
    if event_place:
        return Intent("place", event_place[1], "venue")
    place = re.fullmatch(r"where (?:is|are) (?:the )?(.+?)(?: (located|situated|based|headquartered))?", text)
    if place:
        field = "headquarters" if place[2] in ("based", "headquartered") else "location"
        return Intent("place", place[1], field)
    for verbs in EVENTS:
        match = re.fullmatch(r"(?:when|(?:in )?what year) (?:was|did) (?:the )?(.+?) (?:" + verbs + ")", text)
        if match:
            return Intent("event", match[1], EVENTS[verbs])


@dataclass(frozen=True)
class Fact:
    statement: str
    value: str
    short: str
    strength: int = 3


OCCUPATION = (r"(?:architect|author|novelist|writer|poet|inventor|engineer|scientist|researcher|"
              r"entrepreneur|businesswoman|businessman|explorer|artist|designer|composer|playwright|"
              r"chemist|biologist|mathematician|surgeon|doctor|educator|politician|"
              r"[\w-]{3,}(?:ist|ician)|lawyer|journalist|philosopher|photographer|"
              r"programmer|developer|director|filmmaker|painter|sculptor|historian|physicist|professor)")
PROFESSION = re.compile(rf"(?i:(?:the |an? )?(?:(?:renowned|famous|award-winning|leading) )?"
                        rf"(?:[\w-]+ )?{OCCUPATION}(?: and {OCCUPATION})?),? ")
TITLE = re.compile(r"(?:Dr|Prof|Professor|Sir|Dame|Mr|Ms|Mrs)\.? ")
UNNAMED = re.compile(r"^(?:unknown|anonymous|another|several|multiple|other|some|various|unnamed|"
                     r"nobody|someone|many|others|his|her|their|it|a|an|the)(?: |$)", re.I)
PARTICLES = {"de", "del", "da", "du", "van", "von", "der", "la", "al", "bin", "di", "le"}
INTRO = re.compile(r"(?:(?:In|On|By) (?:\d{1,2} )?(?:[A-Za-z]+ )?(?:\d{1,2}, )?\d{4}|"
                   r"According to (?:the )?[\w' -]{2,60}), ", re.I)
DATE = (r"(?:(?:\d{1,2} )?(?:January|February|March|April|May|June|July|August|September|"
        r"October|November|December) (?:\d{1,2},? )?)?\d{4}")
TAIL = rf"(?: (?:in|on|since|from) {DATE})?"
# Captures are validated as names only after the clause has been bound.
ACTOR = rf"(?P<actor>(?:{PROFESSION.pattern})?[^,;:!?]{{1,110}}?)"
APPOSITIVE = r"(?:, (?:an?|the) [\w' -]{2,55},)?"


def name(raw):
    if re.match(r"(?:an? |the )?(?:unknown|anonymous|unidentified|unnamed) ", raw, re.I):
        return None
    raw = TITLE.sub("", PROFESSION.sub("", raw, count=1), count=1)
    words = raw.split()
    if not 1 <= len(words) <= 8 or UNNAMED.search(raw):
        return None
    for i, part in enumerate(words):
        if 0 < i < len(words) - 1 and part in PARTICLES:
            continue
        if not re.fullmatch(r"[^\W\d_][\w’'-]*|[^\W\d_]\.", part):
            return None
        if part[0].islower() or any(c.isdigit() for c in part) or part.endswith(("'s", "’s")):
            return None
    return raw


def entity_pattern(subject, sentence, previous):
    """Use only aliases explicitly defined here or in the preceding sentence."""
    literal = re.escape(subject).replace("'", "['’]")
    target = rf"(?i:(?:the )?{literal})"
    # A shorter name must be expressly identified as an alias in this source.
    for source in (sentence, previous):
        alias = re.match(rf"{target}, (?:also known as|also called|abbreviated as) ([\w' -]{{2,50}}), ", source)
        if alias and name(alias[1]):
            return rf"(?:{target}|{re.escape(alias[0].rstrip())}|{re.escape(alias[1])})"
        # Expand an acronym only when its letters agree with the supplied name.
        for match in re.finditer(r"((?:[^\W\d_][\w'-]* ){2,10})\(([A-Z]{2,10})\)", source):
            words = match[1].split()
            code = match[2]
            if code.lower() == subject:
                for i in range(len(words)):
                    full = words[i:]
                    if "".join(w[0] for w in full if w.lower() not in {"of", "and", "the"}) == code:
                        return rf"(?:{target}|{re.escape(' '.join(full))}(?: \({code}\))?)"
        defined = re.search(rf"(?<!\w){target} \(([A-Z]{{2,10}})\)", source)
        if defined:
            initials = "".join(w[0] for w in subject.split() if w not in {"of", "and", "the"})
            if initials == defined[1].lower():
                return rf"(?:{target}(?: \({defined[1]}\))?|{defined[1]})"
    return target


def disputes(request, sentence):
    """Keep explicit denials as vetoes only. They can never produce an answer."""
    if request.kind != "actor" or request.predicate not in ROLES:
        return False
    if not re.search(r"\b(?:not|never)\b|n['’]t\b", sentence, re.I):
        return False
    if not re.search(rf"(?<!\w){re.escape(request.subject)}(?!\w)", sentence, re.I):
        return False
    words = {word for group in ROLES[request.predicate] for word in group.split("|") if word}
    words.update(word.removesuffix("ed") for word in list(words) if word.endswith("ed"))
    words.update({"author": ["write"], "winner": ["win"], "builder": ["build"],
                  "creator": ["create"], "composer": ["compose"]}.get(request.predicate, ()))
    return any(re.search(rf"\b{word}\b", sentence, re.I) for word in words)


def actor_patterns(key, target):
    nouns, active, passive = ROLES[key]
    role = rf"(?i:{nouns})"
    subject = target + APPOSITIVE
    yield rf"{ACTOR}{APPOSITIVE} (?:is|was|serves as|served as) (?:currently )?(?:the )?{role} (?:of|at|for) {target}"
    yield rf"{target}['’]s {role} (?:is|was) {ACTOR}"
    yield rf"{target} (?:has|had) {ACTOR} as (?:its )?{role}"
    yield rf"(?i:the )?{role} (?:of|at|for|behind) {target} (?:is|was) {ACTOR}"
    if not active:
        return
    by = rf"(?i:{passive})(?: (?:in|on) {DATE})? by {ACTOR}"
    yield rf"{ACTOR}{APPOSITIVE} (?i:{active}) {target}"
    yield rf"{subject} (?:is|was|has been) (?:originally )?{by}"
    yield rf"{target}, {by}, (?:is|was|opened|stands|became) [^;]{{2,140}}"
    yield rf"{by}, {target} (?:is|was|opened|stands|became) [^;]{{2,140}}"
    # A sequel, adaptation or review of a work does not inherit its creator.
    descriptor = r"(?!(?:[\w'-]+ ){0,8}(?:of|to|from|about|on|based|inspired|adaptation|sequel|review)\b)"
    if key == "author":
        yield rf"{subject} is an? {descriptor}(?:[\w'-]+ ){{0,6}}(?:novel|book|poem|play) by {ACTOR}"
    if key == "designer":
        yield rf"(?i:the )?design of {target} (?:is|was) (?:credited|attributed) to {ACTOR}"
    if key in ("author", "director", "founder", "creator", "designer"):
        yield rf"{subject} is an? {descriptor}(?:[\w'-]+ ){{0,6}}(?:film|novel|company|game|series) (?:written and )?{by}"


def bind_actor(key, target, clause, question):
    if key not in ROLES or re.search(
            r"\b(?:former|acting|interim|candidate|deputy|vice|assistant|next|proposed)\b", clause, re.I):
        return None
    if key in {"leader", "owner", "president", "chair", "ceo", "prime minister", "mayor"}:
        if re.search(r"\b(?:is|serves|leads|owns|heads)\b", question) and re.search(
                r"\b(?:was|were|served|led|owned|stepped down|until|will be)\b", clause, re.I):
            return None
    active = ROLES[key][1]
    if active:
        verbs = rf"\b(?:{active}|{ROLES[key][2]})\b"
        if len(re.findall(verbs, clause, re.I)) > 1:
            return None
    # A date in an unrelated relative clause cannot establish the action date.
    if not YEAR.search(question):
        clause = re.sub(rf", published in {DATE}$", "", clause)
        clause = re.sub(r", (?:who|which) (?:won|was|is|became|later) [^,;]{2,140}$", "", clause)
        clause = re.sub(r" and (?:officially |was )?(?:opened|completed|published) "
                        r"(?:in|on) " + DATE + "$", "", clause)
    # A trailing professional description can be omitted, but never another actor.
    clause = re.sub(rf", (?:an? |the )?(?:[\w-]+ )?{OCCUPATION}$", "", clause)
    for pattern in actor_patterns(key, target):
        matched = re.fullmatch(pattern + TAIL, clause)
        if matched and (actor := name(matched["actor"])):
            return actor


def location_name(value):
    parts = value.replace(",", "").split()
    if parts[0] in {"the", "northern", "southern", "eastern", "western", "central"}:
        parts = parts[1:]
    if not parts:
        return False
    return all(name(word) or (0 < i < len(parts) - 1 and word in PARTICLES | {"of", "the"})
               for i, word in enumerate(parts))


def bind(request, question, sentence, previous):
    """Recognize a complete clause. No search for an arbitrary nearby name or date."""
    key = request.predicate
    target = entity_pattern(request.subject, sentence, previous)
    clause = sentence.removesuffix(".")
    intro = INTRO.match(clause)
    if intro:
        clause = clause[intro.end():]
    strength = 3
    if clause.startswith("It "):
        # Resolve only an immediately preceding simple definition. A second
        # named subject or conjunction makes the antecedent ambiguous.
        definition = re.fullmatch(rf"({target}) (?:(?:is|was) an? [a-z -]{{2,65}}|"
                                  rf"(?:opened|was built|was completed) (?:in|on) {DATE})\.", previous)
        if not definition or re.search(r"\b(?:and|or|near|beside|with)\b", previous[definition.end(1):]):
            return None
        clause = definition[1] + clause[2:]
        sentence = (intro[0] if intro else "") + clause + "."
        strength = 2
    if not key:
        if re.fullmatch(rf"{target} (?:is|was) .+", clause):
            return Fact(sentence, "", sentence, strength)
        return None
    if request.kind == "place":
        prefixes = [rf"{target}{APPOSITIVE} {PLACES[key]}"]
        if key == "headquarters":
            prefixes += [rf"{target}['’]s headquarters (?:is|are) in",
                         rf"(?i:the )?headquarters of {target} (?:is|are) (?:located )?in"]
        for prefix in prefixes:
            match = re.fullmatch(rf"{prefix} ((?:the |northern |southern |eastern |western |central )?"
                                 r"[\w'’-]+(?:,? [\w'’-]+){0,7})", clause)
            if match and location_name(match[1]):
                return Fact(sentence, match[1].casefold(), f"The location is {match[1]}.", strength)
        return None
    if request.kind == "event":
        event = rf"{target}{APPOSITIVE} (?:{key})"
        dated = re.fullmatch(rf"{event} (?:in|on) ({DATE})", clause)
        if dated:
            date = dated[1]
        elif intro and re.fullmatch(event, clause) and re.fullmatch(rf"(?:In|On) {DATE}, ", intro[0]):
            date = intro[0].split(" ", 1)[1][:-2]
        else:
            return None
        return Fact(sentence, date.casefold(), f"The date was {date}.", strength)
    actor = bind_actor(key, target, clause, question)
    if actor:
        value = unicodedata.normalize("NFC", actor.casefold())
        # Initials are valid in the original excerpt but ". " ends a protocol brief.
        short = re.sub(r"\b([^\W\d_])\.(?= )", r"\1", actor)
        role = key.upper() if key == "ceo" else key
        verb = "is" if " is " in question or " serves " in question else "was"
        return Fact(sentence, value, f"The {role} {verb} {short}.", strength)
    return None
