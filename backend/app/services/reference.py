"""English Wikipedia introductions via MediaWiki TextExtracts. No user URLs."""
import re

API = "https://en.wikipedia.org/w/api.php"
SUBJECT = re.compile(
    r"(?:what (?:is|are|was|were)|who (?:is|was)|define|explain|describe|tell me about)"
    r" (?:(?:a|an|(?-i:the)) )?([A-Za-z][A-Za-z0-9 '+()-]{1,74})", re.I)
UNSAFE = re.compile(
    r"\b(?:my|our|private|personal|address|email|phone|confidential|login|credit card|"
    r"current|latest|today|now|live|recent|yesterday|tomorrow|weather|price|forecast|"
    r"capital of|income group|package|papers|studies|version of|ignore|instructions)\b|\d{6}", re.I)


def subject(query):
    match = SUBJECT.fullmatch(query)
    if match and not UNSAFE.search(query):
        return match[1].strip()


def parameters(topic):
    return dict(action="query", format="json", formatversion=2, redirects=1,
                prop="extracts|pageprops|info", exintro=1, explaintext=1,
                ppprop="disambiguation", titles=topic)


def introduction(topic, data, missing, unsupported):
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
    paragraph = " ".join(page["extract"].strip().splitlines()[0].split())
    if not paragraph or "may refer to" in paragraph.lower():
        raise missing
    if len(paragraph) > 1400:
        paragraph = paragraph[:1399].rsplit(" ", 1)[0] + "..."
    source = f"https://en.wikipedia.org/w/index.php?oldid={revision}"
    answer = (f"{paragraph}\n[1] Wikipedia contributors, {title} (introductory excerpt, "
              "whitespace normalized, CC BY-SA 4.0 https://creativecommons.org/licenses/by-sa/4.0/).")
    label = title.split(" (", 1)[0]
    return answer, [source], f"Wikipedia provides an overview of {label}."
