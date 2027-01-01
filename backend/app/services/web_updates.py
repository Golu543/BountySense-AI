"""Small, source-local extractors for software announcements and publication metadata."""
import re
from urllib.parse import urlsplit

from .web_evidence import canonical, INJECTION, UNSAFE
from .web_facts import Fact

CHANNEL = r"stable|beta|alpha|release candidate|rc|nightly"
VERSION = (r"v?(?P<version>\d{1,4}(?:\.\d{1,5}){1,3}"
           r"(?:[-. ]?(?:alpha|beta|rc|nightly|a|b)(?:[.-]?\d+)*)?)(?![\w-]|\.\d)")
UNRELEASED = re.compile(r"\b(?:no|planned|expected|upcoming|future|scheduled|experimental|preview of|"
                        r"includes?|ships with|depends upon|upgrades? to|"
                        r"will|requires?|depends on|uses?|using|bundles?|minimum|compatible with|support for|"
                        r"end of life|withdrawn|yanked|deprecated|older|previous)\b", re.I)


def release_query(text):
    text = text.removesuffix(" on github")
    text = re.sub(r"\bgithub (?=release\b)", "", text)
    text = re.sub(r"^(?:what is )?([\w.+#-]+)'s (latest|current) (stable )?(release|version)$",
                  r"\2 \3\4 of \1", text)
    text = re.sub(r"^(?:what is (?:the )?)?(latest|current) ([\w.+#-]+) stable (release|version)$",
                  r"\1 stable \3 of \2", text)
    prefix = rf"(?:what is (?:the )?)?(?:latest|current) (?:({CHANNEL}) )?"
    match = re.fullmatch(prefix + r"(?:pypi )?(?:release|version|build) (?:of|for) (?:the )?(.+)", text)
    if not match:
        match = re.fullmatch(prefix + r"(.+?) (?:version|release|build)", text)
    if not match:
        match = re.fullmatch(rf"(?:what is (?:the )?)?(?:latest|current) ({CHANNEL}) "
                             r"(?:of|for) (?:the )?(.+)", text)
    if not match:
        return None
    channel, product = match.groups()
    product = re.sub(r" (?:programming language|language|framework|on pypi)$", "", product)
    if not re.fullmatch(r"[\w.+#/-][\w .+#/-]{0,75}", product):
        return None
    return product, "rc" if channel == "release candidate" else channel or "stable"


def release(spec, sentence, url):
    product, channel = spec
    # Multiple version numbers can describe a dependency or competing channels.
    # Do not choose whichever number happens to be closest to the product name.
    if (UNRELEASED.search(sentence) or UNSAFE.search(sentence) or INJECTION.search(sentence)
            or len(re.findall(r"(?<![\w.])" + VERSION, sentence, re.I)) != 1):
        return None
    subject = r"(?<![\w.-])(?P<product>" + re.escape(product) + r")(?![\w-])"
    forms = (
        rf"{subject} (?:version |release |v)?{VERSION}",
        rf"(?:release|version|build) (?:of|for) {subject}[,:]? (?:is |was )?(?:version )?{VERSION}",
        rf"{subject}['’]s (?:latest|current) (?:(?:{CHANNEL}) )?(?:release|version|build) is {VERSION}",
        rf"(?:version |release )?{VERSION} (?:of|for) {subject}",
        rf"{subject} (?:team )?(?:has )?(?:released|announced) (?:version )?{VERSION}",
    )
    for pattern in forms:
        match = re.search(pattern, sentence, re.I)
        if match:
            break
    else:
        return None
    if not re.search(r"\b(?:release[ds]?|announc(?:ing|ed?|es)|available|published|latest|pypi lists)\b",
                     sentence, re.I):
        return None
    version = match["version"]
    suffix = re.search(r"[a-z]+", version.lower())
    tag = {"a": "alpha", "b": "beta"}.get(suffix[0], suffix[0]) if suffix else None
    labels = set(re.findall(rf"\b(?:{CHANNEL}|preview|pre-release)\b", sentence.lower()))
    labels = {"rc" if label == "release candidate" else label for label in labels}
    if (tag and tag != channel) or (labels - {channel}) or (channel != "stable" and not tag and channel not in labels):
        return None
    host = urlsplit(url).hostname
    # Exact project domain or its subdomain, not a keyword inside an arbitrary host.
    project = re.sub(r"\W", "", product)
    official = bool(project and re.sub(r"\W", "", host.split(".")[-2]) in {project, project+"lang"})
    qualifier = channel + " " if labels or tag else ""
    short = f"{match['product']} {qualifier}release {version}."
    statement = sentence.rstrip(".") + "."
    if re.search(r"[|#<>*]|\.\.\.|\brelease notes\b", statement, re.I) or len(statement) > 140:
        statement = short
    return Fact(statement, version.lower(), short, 4 if official else 3)


def research_query(text):
    match = re.fullmatch(r"(?:(?:show|find|list) )?(?:(?:latest|recent) )?"
                         r"(?:research(?: papers)?|papers|studies) (?:on|about) (.+)", text)
    if match and not re.search(r"\b(?:since|between|from|before|after|except|without)\b", match[1]):
        return match[1]


def publication(topic, title, content, terms):
    """A search hit can substantiate the existence of a paper, not its findings."""
    if (not 10 <= len(title) <= 240 or UNSAFE.search(title) or INJECTION.search(title)
            or re.search(r"[|#*<>]|\b(?:retraction|editorial|review of|news|advertisement)\b", title, re.I)
            or re.search(r"\b(?:retracted|withdrawn|no study|not published)\b", content, re.I)):
        return None
    required = {canonical(t) for t in terms(topic)}
    if not required or not required <= {canonical(t) for t in terms(title)}:
        return None
    # A DOI in a bibliography may refer to a different publication.
    identifiers = re.findall(r"\b10\.\d{4,9}/[-a-z0-9._;()/]+", content, re.I)
    doi = re.search(r"\bdoi\s*:?\s*(10\.\d{4,9}/[-a-z0-9._;()/]+)", content, re.I)
    if len(identifiers) != 1 or re.search(r"\b(?:references?|cites?|cited|related|see also)\b", content, re.I):
        doi = None
    if not doi and not re.search(r"\b(?:researchers|study|journal|published|abstract|university|"
                                 r"research|paper|doi|findings|measurements)\b", content, re.I):
        return None
    label = title.rstrip(".")
    statement = f"Research title: {label}."
    if doi:
        statement += " DOI " + doi[1].rstrip(".") + "."
    short = f"{label}."
    if len(short) > 80 or re.search(r"[:()?;]", short):
        short = f"A publication on {topic} is listed."
    return Fact(statement, "", short, 3 if doi else 2)
