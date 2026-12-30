"""Identify the requested relationship before selecting a cited excerpt."""
import re

# Each capture contains only the subject, never the surrounding question.
SUBJECT = r"(?:(?:a|an|(?-i:the)) )?([A-Za-z][A-Za-z0-9 '+()-]{1,74}?)"
PATTERNS = {
    "person": r"who (?:is|was) {}",
    "headquarters": r"where is {} (?:headquartered|based)",
    "location": r"where (?:is|are) {}(?: located| situated)?",
    "birth": r"when was {} born",
    "death": r"when did {} die",
    "built": r"when was {} (?:built|constructed)",
    "founded": r"when was {} (?:established|founded)",
    "start": r"when did {} (?:begin|start)",
    "end": r"when did {} end",
    "event": r"when did {} (?:take place|happen|occur)",
    "moons": r"how many (?:natural satellites|moons) (?:does|do) {} have",
    "height": r"how (?:high|tall) is {}",
    "length": r"how long is {}",
    "overview": r"(?:what (?:is|are|was|were)|define|explain|describe|tell me about) {}",
}


def parse(query):
    for intent, template in PATTERNS.items():
        match = re.fullmatch(template.format(SUBJECT), query, re.I | re.ASCII)
        if match:
            topic = match[1].strip()
            if intent == "moons":
                topic = "Moons of " + topic
            return topic, intent


YEAR = r"\b[1-9]\d{2,3}\b"
PERSON = (r"\b(?:poet|author|scientist|politician|physicist|philosopher|inventor|"
          r"chemist|mathematician|painter|writer|artist|engineer|novelist|singer|"
          r"actor|actress|composer|musician|astronomer|biologist|entrepreneur|"
          r"historian|athlete|playwright|explorer|programmer|director|activist)\b")
ORGANIZATION = r"\b(?:company|corporation|agency|organi[sz]ation|university|institute|bank|firm|association)\b"
PLACE = (r"\b(?:country|city|state|province|river|mountain|stratovolcano|volcano|district|"
         r"village|town|lake|island|building|landmark|castle|monument|temple|"
         r"citadel|site|sea|ocean|park|desert|glacier|mausoleum|continent|capital)\b")
COUNT = (r"\b(?:\d{1,4}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|"
         r"twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty)"
         r" (?:(?:confirmed|known|natural|named) ){0,3}(?:moons?|satellites?)\b")
DISTANCE = r"\b\d[\d,.]*\s*(?:kilomet(?:re|er)s?|met(?:re|er)s?|km|m|ft|feet|miles?)\b"


def classify(description, intro):
    lead = intro[:350]
    for text in (description, lead):
        if re.search(r"\bborn\b.{0,30}" + YEAR, text, re.I):
            return "person"
        matches = [(m.start(), kind) for kind, pattern in (
            ("person", PERSON), ("organization", ORGANIZATION), ("place", PLACE))
            if (m := re.search(pattern, text, re.I))]
        if matches:
            return min(matches)[1]
    return "concept"


# Only accept a value in a construction that binds it to the article subject.
# Unsupported prose is preferable to returning a nearby date or measurement.
MONTH = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
DATE = (rf"(?:(?:\d{{1,2}} )?{MONTH} (?:\d{{1,2}},? )?)?{YEAR}"
        r"(?: \[[^\]]{1,48}\])?")
RANGE = DATE + r"\s*(?:[-\u2013\u2014]|to)\s*" + DATE
VERBS = {
    "built": r"(?:was |is )?(?:built|constructed|erected)",
    "founded": r"(?:was )?(?:founded|established|incorporated)",
    "start": r"(?:began|started|broke out|commenced)",
    "end": r"(?:ended|concluded|finished)",
    "event": r"(?:took place|occurred|happened|was fought|was held)",
}
ON_DATE = (r" (?:(?:from|in|on|between) )?(?:(?:Monday|Tuesday|Wednesday|Thursday|"
           r"Friday|Saturday|Sunday),? )?" + DATE)


def supported(intent, kind, text, title=""):
    if intent == "overview":
        return True
    if intent == "person":
        return kind == "person"
    if not title:
        return False
    name = title.split(" (", 1)[0]
    subject = r"(?:the )?" + re.escape(name)
    # Ignore pronunciation notes, but retain calendar dates.
    lead = re.sub(r" *\([^()\d]{0,160}\)", "", text[:1400])
    if intent in ("birth", "death"):
        if kind != "person":
            return False
        tokens = name.split()
        if len(tokens) > 8:
            return False
        full = r"(?: [\w.'-]+){0,4} ".join(map(re.escape, tokens))
        bio = r"^(?:(?:Sir|Dame|Dr\.?) )?" + full
        verb = "born" if intent == "birth" else "died"
        life = r" \((?:[^()\d]{0,90}; )?\s*" + RANGE + r"\s*\)"
        return re.match(bio + "(?:" + life + r"| (?:\(|was )?" + verb + ON_DATE + ")", lead, re.I)
    if intent == "moons":
        if not name.lower().startswith("moons of "):
            return False
        planet = re.escape(name[9:])
        if re.search(r"\b(?:formerly|disproved|disputed|hypothetical|unconfirmed|not|once)\b",
                     lead.split(". ", 1)[0], re.I):
            return False
        return re.match(rf"^(?:{planet} has {COUNT}|(?:the |there are )?{COUNT} of "
                        rf"(?:the planet )?{planet})\b", lead, re.I)
    if intent == "location":
        if kind != "place" or not re.match(subject + r"\b", lead, re.I):
            return False
        first = lead.split(". ", 1)[0]
        if re.search(r"\b(?:featured|published|appeared|mentioned|depicted|shown|reported|"
                     r"named after|described|not|formerly)\b", first, re.I):
            return False
        return re.search(r"\b(?:is|are|lies|sits|stands|situated|located)\b[^.;]{0,145}?"
                         r" (?:in|between|on|along|near) (?:[a-z]+ ){0,6}[A-Z]\w+", first)
    if intent == "headquarters":
        return kind == "organization" and re.match(
            subject + r"(?: (?:Corporation|Inc|LLC))? is (?:an? )?[\w -]{0,75}"
            r"(?:headquartered|based) in \w+", lead, re.I)
    if intent in ("height", "length"):
        before, after = (("height|elevation|altitude", "high|tall|above sea level")
                         if intent == "height" else ("length", "long"))
        unit = DISTANCE + r"(?: \([^)]{1,55}\))?"
        direct = rf"(?:is |at |lies at ){unit} (?:{after})\b"
        measure = rf"(?:(?:has a |has an |with a |its |the )?(?:total )?(?:{before}) (?:of |is )){unit}"
        if re.match(subject + rf"(?:, also known as [^,]{{1,45}},)? (?:{direct}|{measure})", lead, re.I):
            return True
        if re.match(subject + r" is ", lead, re.I):
            # Permit only an immediate continuation referring back to the subject.
            second = lead.partition(". ")[2]
            if re.match(rf"(?:It |{subject} )?(?:{direct}|{measure})", second, re.I):
                return True
            return re.match(rf"(?:Designed by [^.]+, )?it is [^.,]+, {measure}", second, re.I)
        return False
    if intent in ("start", "end") and kind != "person":
        if re.match(subject + rf"(?:, [^()]+)? \(?{RANGE}", lead, re.I):
            return True
    if intent == "founded" and kind == "organization":
        if re.match(subject + r" is (?:an? )?[\w -]{1,60} (?:founded|established) (?:in|on) " + DATE, lead, re.I):
            return True
    direct = rf"(?:^|\. ){subject}(?: (?:LLC|Inc))? {VERBS[intent]}{ON_DATE}"
    if re.search(direct, lead, re.I):
        return True
    if intent == "built":
        for sentence in lead.split(". "):
            if re.search(r"\b(?:not|never|allegedly|planned|incorrectly)\b", sentence, re.I):
                continue
            if re.search(rf"\b(?:built {subject} (?:in|from) {DATE}|construction of {subject} "
                         rf"(?:began|started|was commenced)(?: by [^.]{{1,55}})? on {DATE})", sentence, re.I):
                return True
    return False
