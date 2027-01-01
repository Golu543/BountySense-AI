"""Privacy boundaries and time constraints shared by search providers."""
from calendar import monthrange
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import re
import unicodedata
from urllib.parse import unquote, urlsplit


PRIVATE = re.compile(
    r"\b(?:my(?!-)|our|your|mine|personal|private|confidential|login|passwords?|passphrase|"
    r"api[ _-]?keys?|secret|bearer|credentials?|tokens?|ssn|passport|bank account|"
    r"email|e-mail|phone number|contact details|home address|street address|credit card|"
    r"wallet address|seed phrase|session (?:id|cookie)|access key|pin code|social security|"
    r"mobile number|account number|routing number|mailing address|date of birth and address|"
    r"otp|verification code|one.time password|security code|auth code|private key|"
    r"ignore (?:all |previous )?instructions)\b|"
    r"gh[pousr]_|github_pat_|tvly-|\bsk-|AKIA[A-Z0-9]{12,}|[a-z0-9]{30,}|"
    r"(?<!\w)(?:\+?\d[ ().-]*){9,}(?!\w)|\b(?:\d{1,3}\.){3}\d{1,3}\b", re.I)
UNSAFE_PARAM = re.compile(
    r"[?&;][^=&;]*(?:token|password|passwd|secret|signature|session|credential|auth|"
    r"key|cookie|email|redirect|return_url|callback|sig|next|destination|url)=", re.I)
DOMAIN = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}", re.I | re.ASCII)


# Only exempt a public compound, never the rest of the query. In particular
# "private network" must not hide a following address, key or credential.
PUBLIC_TERM = re.compile(
    r"\b(?:private (?:equity|sector|enterprise|companies|cloud|schools?|browsing|networks?|property)|"
    r"personal (?:computers?|computing|finance|development|protective equipment)|"
    r"secret (?:ballots?|service)|(?:coal|gold|copper|silver|salt) mines?|"
    r"our (?:solar system|galaxy|planet|universe)|"
    r"e-?mail (?:filtering|protocols?|encryption|marketing|delivery|clients?|servers?))\b", re.I)
PUBLIC_HOWTO = re.compile(
    r"^(how (?:do|can|should) i (?:improve|optimize|debug|speed up|update|test|install|configure)) "
    r"my (?=(?:(?:python|java|javascript|rust|react|docker|linux|web) )?"
    r"(?:code|app|website|application|project|container|computer|browser)(?:\?|$))", re.I)


def public_terms(text):
    return PUBLIC_HOWTO.sub(r"\1 ", text)


def sensitive(text):
    normalized = unicodedata.normalize("NFKC", text)
    screened = PUBLIC_TERM.sub(" ", public_terms(normalized))
    if screened != normalized and re.search(
            r"\b(?:address|keys?|identifiers?|history of my|records?|accounts?|contacts?|details of)\b",
            screened, re.I):
        return True
    return bool(PRIVATE.search(screened) or re.search(
        r"[@\\|<>]|://|(?:^|\s)(?:www\.|//|\.\./)|%[a-f0-9]{2}", normalized, re.I)
        or any(unicodedata.category(c) in ("Cc", "Cf", "Cs") for c in normalized))


def safe_link(value):
    """Validate citation text only. Never resolve a hostname or follow a link."""
    if (not isinstance(value, str) or len(value) > 500
            or re.search(r"[\x00-\x20\x7f\s\\@<>\"\x60]|%(?![a-f0-9]{2})", value, re.I)):
        return False
    try:
        url = urlsplit(value)
        host = url.hostname or ""
        if (url.scheme != "https" or not DOMAIN.fullmatch(url.netloc) or len(host) > 253
                or host.endswith((".local", ".localhost", ".internal", ".test", ".invalid",
                                  ".home", ".lan", ".onion"))):
            return False
        decoded = unquote(value.partition(url.netloc)[2], errors="strict")
    except ValueError:
        return False
    return not (re.search(r"[\x00-\x1f\x7f\\@<>]|%[a-f0-9]{2}|://|(?:^|=)//", decoded, re.I)
                or any(unicodedata.category(c) in ("Cc", "Cf", "Cs") for c in decoded)
                or UNSAFE_PARAM.search(decoded.replace("#", "?"))
                or re.search(r"gh[pousr]_|github_pat_|tvly-|AKIA[A-Z0-9]{12,}", decoded, re.I))


COUNTS = {word: number for number, word in enumerate(
    "one two three four five six seven eight nine ten eleven twelve".split(), 1)}
PERIOD = re.compile(
    r"\b(?:(?:in|over|from|within|during|for) (?:the )?)?"
    rf"(?P<period>past|last|this) (?:(?P<count>[1-9]\d{{0,3}}|{'|'.join(COUNTS)})[ -])?"
    r"(?P<unit>minute|hour|day|week|month|year)s?\b", re.I)
NOW = re.compile(r"\b(?:now|today|latest|current|recent|live|news|currently|yesterday|tomorrow)\b|"
                 + PERIOD.pattern, re.I)
VOLATILE = re.compile(r"\b(?:weather|forecast|temperature|stock price|share price|exchange rate|"
                      r"market price|live score|price of)\b")
YEAR = re.compile(r"\b(?:1[0-9]{3}|20[0-9]{2})\b")


def without_period(text):
    """Strip only the bound duration, preserving quantities and product numbers."""
    return " ".join(PERIOD.sub(" ", text).split()).strip(" ,")


def period_start(now, count, unit):
    if unit in ("month", "year"):
        # A rolling month from March 31 starts on the last day of February.
        year, month = divmod(now.year * 12 + now.month - 1 - count * (12 if unit == "year" else 1), 12)
        if year < 1:
            return datetime.min.replace(tzinfo=timezone.utc)
        return now.replace(year=year, month=month + 1, day=min(now.day, monthrange(year, month + 1)[1]))
    return now - timedelta(**{unit + "s": count})


def window(text, now):
    """Brave page-date hint plus inclusive UTC limits verified on each result."""
    text = text.casefold()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if "yesterday" in text:
        day = midnight - timedelta(days=1)
        return f"{day.date()}to{day.date()}", day, midnight - timedelta(microseconds=1)
    if "today" in text:
        return "pd", midnight, now
    period = PERIOD.search(text)
    if period:
        kind, count, unit = period.groups()
        end = now
        if count or kind == "past" or (kind == "last" and unit in {"minute", "hour", "day"}):
            amount = COUNTS.get(count) or int(count or 1)
            start = period_start(now, amount, unit)
        else:
            start = {
                "minute": now.replace(second=0, microsecond=0),
                "hour": now.replace(minute=0, second=0, microsecond=0),
                "day": midnight,
                "week": midnight - timedelta(days=now.weekday()),
                "month": midnight.replace(day=1),
                "year": midnight.replace(month=1, day=1),
            }[unit]
            if kind == "last":
                end = start - timedelta(microseconds=1)
                start = period_start(start, 1, unit)
        return f"{start.date()}to{end.date()}", start, end
    if re.search(r"\b(?:now|live|tomorrow)\b", text) or (VOLATILE.search(text) and not YEAR.search(text)):
        days = 1
    elif re.search(r"\b(?:news|headlines|breaking)\b", text):
        days = 7
    elif re.search(r"\b(?:latest|recent) (?:research|papers|studies)\b", text):
        start = midnight - timedelta(days=89)
        return f"{start.date()}to{now.date()}", start, now
    elif re.search(r"\b(?:latest|current)\b", text) and re.search(r"\b(?:release|version|build)\b", text):
        return "py", now - timedelta(days=365), now
    elif NOW.search(text) or re.search(
            r"\b(?:hiring|job openings|vacancies|ceo|president|prime minister|mayor|leads)\b", text
    ) and not (YEAR.search(text) or re.search(r"\b(?:was|former|first|previous)\b", text)):
        days = 31
    else:
        return None, None, now
    return {1: "pd", 7: "pw", 31: "pm"}[days], now - timedelta(days=days), now


# A dated index record can establish freshness for a report, but cannot
# override a contrary event date. Encyclopedia revisions have no such signal.
MONTH = (r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
         r"Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)")
EVENT_DATE = re.compile(
    rf"\b(?:\d{{4}}-\d{{2}}-\d{{2}}|\d{{1,2}} {MONTH} \d{{4}}|{MONTH} \d{{1,2}}, \d{{4}})\b", re.I)


def passage_in_window(sentence, limits, *, require_date):
    _, start, end = limits
    if not start:
        return not require_date
    found = False
    for match in EVENT_DATE.finditer(sentence):
        for fmt in ("%Y-%m-%d", "%d %B %Y", "%B %d, %Y", "%d %b %Y", "%b %d, %Y"):
            try:
                day = datetime.strptime(match[0], fmt).replace(tzinfo=timezone.utc)
                break
            except ValueError:
                continue
        else:
            return False
        if not start <= day <= end:
            return False
        found = True
    if require_date and not found:
        return False
    return all(start.year <= int(y) <= end.year for y in re.findall(
        r"\b(?:in|on|during|since|from|until|before|after) ((?:19|20)\d\d)\b", sentence, re.I))


def dated(row, limits):
    """A crawl date is not a publication date."""
    _, start, end = limits
    raw = row.get("page_age") or row.get("published_date")
    if not raw:
        return start is None, ""
    try:
        try:
            stamp = datetime.fromisoformat(raw)
        except ValueError:
            stamp = parsedate_to_datetime(raw)
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        return (start is None or stamp >= start) and stamp <= end, str(stamp.astimezone(timezone.utc).date())
    except (TypeError, ValueError, OverflowError):
        return False, ""
