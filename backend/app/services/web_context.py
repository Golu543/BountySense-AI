"""Resolve one local reference. All output goes back through the normal evidence gates."""
import re

from .web_evidence import canonical, UNSAFE


def expand(topic, sentence, heading, previous, tokens, terms):
    if UNSAFE.search(previous + " " + heading):
        return sentence
    if topic.startswith("why "):
        # Only a complete preceding proposition can supply the effect.
        cause = re.fullmatch(r"This (?:happens|occurs) because (.+)\.", sentence)
        if cause and previous.endswith(".") and not re.search(
                r"\b(?:and|or|but|unknown|unclear)\b|[,;:]", previous + " " + sentence, re.I):
            words = {canonical(t) for t in terms(previous)}
            if tokens and all(canonical(t) in words for t in tokens):
                return previous[:-1] + " because " + cause[1] + "."
        return sentence

    count = re.fullmatch(r"how many ([\w -]{2,30}) does (?:the )?(.+?) have", topic)
    field = re.fullmatch(r"what is (?:the )?([\w -]{2,32}) (?:of|in) (?:the )?(.+)", topic)
    if not count and not field:
        return sentence
    attribute, entity = (count or field).groups()
    target = rf"(?i:(?:the )?{re.escape(entity)})"
    if previous:
        # A single entity with a plain, lowercase description, no second referent.
        definition = re.fullmatch(rf"({target}) is an? ([a-z -]{{2,40}})\.", previous)
        if not definition or re.search(r"\b(?:near|and|or|beside|with|of|in|for)\b", definition[2]):
            return sentence
        subject = definition[1]
    elif re.fullmatch(target, heading):
        subject = heading
    else:
        return sentence
    if count and re.fullmatch(rf"It has [\d,]+ {re.escape(attribute)}\.", sentence, re.I):
        return subject + sentence[2:]
    if field:
        label = re.escape(attribute)
        match = re.fullmatch(rf"(?:Its {label} is |{label}: )([^:;!?|]{{1,65}}?)\.?", sentence, re.I)
        if match:
            value = match[1]
            if re.search(r"\b(?:unknown|unavailable|pending|none|n/a|unreported|unclear|tbd|or|but)\b", value, re.I):
                return sentence
            if attribute in {"height", "length", "distance", "depth", "width"}:
                if not re.fullmatch(r"\d+(?:,\d{3})*(?:\.\d+)? (?:m|km|metres?|meters?|miles?|feet|cm)", value, re.I):
                    return sentence
            elif attribute == "population":
                if not re.fullmatch(r"\d+(?:,\d{3})*(?: (?:people|residents))?", value, re.I):
                    return sentence
            elif attribute not in {"currency", "capital", "main ingredient", "official language",
                                   "national flower", "national bird"} or not re.fullmatch(
                                       r"[^\W\d_][^\W\d_ '’-]*(?:[ '’-][^\W\d_]+){0,6}", value):
                return sentence
            return f"{subject}'s {attribute} is {value}."
    return sentence
