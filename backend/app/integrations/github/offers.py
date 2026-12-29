"""Miner-only normalization. Keep the original audit and citation gates."""
import re

from . import boards, provenance, verify

REQUEST = re.compile(
    r"\b(?:(?:bounty|reward) request|request(?:ing|ed)? (?:a |an )?(?:\$|bounty|reward)|"
    r"requesting|seeking|looking for|please (?:add|fund)|"
    r"paid (?:plans?|subscriptions?)|"
    r"wish(?:ing)? for|can anyone|would anyone|example|hypothetical)\b", re.I)
UNIT = re.compile(
    r"(?:\$\s*|USD\s+)[\d,.]+\s*(?:\(([a-z]{2,10})\)|"
    r"(credits?|points?|tokens?|USDT|USDC|ETH|BTC|CAD|AUD|EUR|INR|GBP|LT|RTC)\b)", re.I)
FOREIGN = re.compile(r"\b(?:NZD|HKD|SGD|CAD|AUD|JPY|CHF|BRL|XMR|LTC|BNB|SOL|DOGE|DAI|XRP|"
                     r"crypto(?:currency)?|bitcoin|litecoin|ether(?:eum)?|stablecoins?|gift[ -]?cards?|"
                     r"reward points?|(?:british )?pounds?|euros?|(?:nz|hk|australian|canadian) dollars?|"
                     r"vouchers?|credits?)\b|\b(?:NZ|HK|CA|AU|A|C|S)\$|[€£¥]", re.I)
PAYMENT_UNIT = re.compile(r"(?:\$|USD\s+)\s*[\d,.]+[ \t]+(?:in|via|as)\s+"
                          r"(?!USD\b|US dollars?\b|cash\b|PayPal\b|bank transfer\b)", re.I)
CODE = re.compile(r"(?:\$|USD\s+)\s*[\d,.]+[ \t]+(?:in[ \t]+)?([A-Z]{2,8})\b")
AMBIGUOUS_CODE = re.compile(r"(?:\$|USD\s+)\s*[\d,.]+[ \t]+([a-z]{3})\b", re.I)


# Distinguish how the contributor is paid from what the work implements.
# Never infer a fixed sum from a rate, a benefit's retail value or a range.
RANGE = re.compile(
    r"(?:\d[\d,.]{0,15}\s*(?:to|or|[-\u2013\u2014])\s*|[-\u2212])(?:USD\s+|US\$|\$)\s*\d"
    r"|(?:USD\s+|US\$|\$)\s*[\d,.]+\s*(?:to\b|or\b|[-\u2013\u2014])\s*\d", re.I)
PERIOD = (r"(?:seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|weeks?|wks?|months?|mos?|"
          r"quarters?|years?|yrs?|annum|h|d|wk|mo|yr)")
FREQUENCY = (r"(?:(?:(?:bi|semi)[- ]?)?(?:hourly|daily|weekly|monthly|quarterly|yearly|annually)"
             r"|recurring|recurrent|fortnightly|annual|p\.?a\.?)")
ALTERNATIVE = (r"(?:shares?|equity|(?:company |restricted )?stock(?: options?)?|"
               r"(?:virtual|digital|in[- ]game) currenc(?:y|ies)|(?:loyalty|airline|reward) miles|"
               r"(?:expense )?reimbursements?|profit[- ]sharing|royalties|revenue share|barter)")
ALTERNATIVE_ONLY = re.compile(
    rf"\b{ALTERNATIVE}(?:[- ]based (?:pay|compensation|reward)|\s+(?:only|instead of (?:cash|USD)|as (?:payment|compensation)))\b"
    rf"|\b(?:receive|paid|payable|payment|settlement|compensation|payout|reward|bounty)"
    rf"[ \t:=_-]+(?:\d{{1,3}}(?:\.\d+)?%\s*)?{ALTERNATIVE}\b"
    rf"|\b(?:paid|pay|compensate|settle|receive|payout|payment|settlement|compensation)"
    rf"[^.!?\n]{{0,48}}?\b(?:in|via|with|as|by|using)\s+(?:our |company )?{ALTERNATIVE}\b"
    rf"|\b(?:expenses? only|reimbursement for expenses?)\b", re.I)
BENEFIT = (rf"(?:{ALTERNATIVE}|discounts?|coupons?|promo(?:tional)?(?: codes?| benefits?| offers?)?|"
           r"(?:gift|prepaid)[ -]?cards?|subscriptions?|merch(?:andise)?|swag|vouchers?|"
           r"credits?|tokens?|points?|crypto(?:currency)?|store credit|equivalent)")
TERMS = re.compile(
    rf"(?:/|\bper[\s-]+)\s*\w+"
    rf"|\b(?!and\b)(?:an?|each|p\s*/|x\s*\d+)\s*{PERIOD}\b|\bevery\s+\w+"
    rf"|\bfor\s+(?:\d+\s+)?(?:store\s+)?(?:tokens?|credits?|points?|coupons?)\b"
    rf"|\b(?:{FREQUENCY}|{BENEFIT}|off|maximum|max)\b", re.I)
SETTLEMENT = re.compile(
    rf"\b(?:paid|payable|payment|payout|settlement|compensation|reward|bounty|rate|billed)"
    rf"\s*(?:[:=-]\s*)?(?:(?:will be|is|in|as|by|via|only|with|using|a|an|store|platform|cloud)\s+){{0,5}}"
    rf"(?:{BENEFIT}|{FREQUENCY}|every\s+\w+|per\s+{PERIOD})\b"
    rf"|\b{FREQUENCY}\s+(?:rate|bounty|pay|reward|payment)\b", re.I)
TASK = re.compile(r"\s+(?:for|to)\s+(?!\d|each\b|every\b|an?\s+(?:hour|day|week|month|year)\b)", re.I)
MIXED = re.compile(
    rf"(?:\+|\b(?:plus|or|and|paid in|payable in|worth of|redeemable for)\b)"
    rf"\s*(?:(?:an?|the|\d+%?)\s+)?(?:{BENEFIT}|{FREQUENCY})\b", re.I)


# Limit this exception to explicit engineering verbs followed by software
# components. Never remove an amount, settlement clause or denomination.
TECHNICAL_OBJECT = re.compile(
    r"\b((?:for|to)\s+(?:fix(?:ing)?|implement(?:ing)?|add(?:ing)?|updat(?:e|ing))\s+"
    r"(?:(?:a|the)\s+)?)(?:gift[ -]?cards?|credits?|crypto|(?:hourly|daily|weekly|monthly) rate|"
    r"coupon and discount)(?=\s+(?:validation|counter|ui|logic|"
    r"(?:price )?widget|parser|settings|dashboard|screen|component|tests?)\b)", re.I)


# Mask only explicit software objects, leaving settlement terms intact.
CREDIT_WORK = re.compile(
    r"\b((?:fix(?:ing)?|implement(?:ing)?|add(?:ing)?|updat(?:e|ing)|repair(?:ing)?|test(?:ing)?)"
    r"[ \t]+(?:support for )?(?:(?:the|a) )?)credit[ -](?:card|balance)[ \t]+"
    r"(?:processing|processor|authorization|authorisation|handling|integration|logic|validation|fields?|forms?|input|parser|ui|component|settings|tokenization|counter)\b",
    re.I)

NON_STATUS = re.compile(
    r"\b(?:rights reserved|reserved (?:keywords?|words?|names?|namespaces?|identifiers?|characters?|ports?|bytes?|bits?|memory|fields?)"
    r"|(?:time|steps?|actions?|snapshots?) taken"
    r"|(?:variable|value|property|field|pointer|index) (?:(?:is|was|has been) )?assigned to"
    r"|(?:(?:not|never|isn't|hasn't) (?:yet |currently |been )*|(?:no one|nobody) (?:has )?)"
    r"(?:assigned|reassigned|reserved|claimed|taken))\b", re.I)


# A negated verb can govern a positive second target ("not to A but to B").
# Retain the status in ambiguous transfers. A denial never releases an earlier claim.
TRANSFER = re.compile(
    r"^[^.!?\n]{0,100}?(?:\b(?:but|instead|rather|except|however|now|actually)\b"
    r"|[,;]\s*(?:only\s+)?(?:to\b|by\b|for\b|@|[\w-]+\s+(?:has it|owns it|took it)\b))", re.I)


def status_text(text):
    def mask(match):
        phrase = match[0]
        if (re.search(r"\b(?:assigned|reassigned|reserved|claimed|taken)$", phrase, re.I)
                and not phrase.lower().startswith(("rights ", "time ", "step", "action", "snapshot"))
                and TRANSFER.match(text[match.end():match.end() + 120])):
            return phrase
        return " "
    return NON_STATUS.sub(mask, text)


def payment_context(text):
    text = CREDIT_WORK.sub(r"\1component", text)
    return TECHNICAL_OBJECT.sub(r"\1component", text)


def unsupported_terms(text):
    text = text.replace(chr(96), "").replace("**", "")
    if RANGE.search(text) or SETTLEMENT.search(text) or MIXED.search(text):
        return True
    prices = verify.PRICE.finditer(text)
    price = next(prices, None)
    if price:
        if next(prices, None):
            return True
        # Work descriptions such as "for fixing subscription settings" are
        # outside the price phrase. Explicit settlement language still wins.
        before = text[:price.start()].rstrip(" \t:-(")
        after = text[price.end():].strip()
        if re.search(rf"\b(?:{BENEFIT}|{FREQUENCY})$", before, re.I):
            return True
        if TERMS.search(TASK.split(" " + after, maxsplit=1)[0]):
            return True
    return False


def currency(text):
    """The feed's bare dollar convention applies only without conflicting units."""
    text = payment_context(text)
    if unsupported_terms(text) or NONCASH.search(text) or FOREIGN.search(text) or PAYMENT_UNIT.search(text):
        return None
    if any((a or b).upper() != "USD" for a, b in UNIT.findall(text)):
        return None
    if any(code.lower() not in {"usd", "for", "was", "not", "per", "and", "has", "can", "may", "via"}
           for code in AMBIGUOUS_CODE.findall(text)):
        return None
    if any(code not in ("USD", "ON", "IF", "FOR", "IS", "NOT", "TO", "IN")
           for code in CODE.findall(text)):
        return None
    return "USD" if verify.PRICE.search(text) else None


SUFFIX = re.compile(r"(?<![\w$.,])((?:\d{1,3},\d{3}|\d{1,6})(?:\.\d{1,2})?)[ \t]+USD\b", re.I)
MULTILINE = re.compile(r"(?im)^([ \t]*(?:bounty|reward|payout)\s*:[ \t]*)\r?\n[ \t]*(?=\$|USD |\d)")
NEGATIVE = re.compile(r"\b(?:not (?:being )?paid|no longer funded|not a paid|no paid bounty)\b", re.I)
ENDED = re.compile(r"\b(?:bounty|offer|reward)\s+(?:(?:has|is|was|been)\s+)*"
                   r"(?:expired|withdrawn|cancelled|canceled|claimed|already paid)\b", re.I)
CONDITIONAL = re.compile(r"\b(?:if funded|not yet funded|pending funding|subject to funding|"
                         r"(?:may|might|could) (?:be paid|award|pay)|would pay|unfunded|not guaranteed|contingent on|"
                         r"(?:if|once|when|pending|awaiting|depends? on|conditional on|subject to|unless)\b[^\n.!?]{0,70}"
                         r"\b(?:donors?|funds|money|capital|funding|sponsorship|budget|financing|approval|sponsors?|grants?|funded))\b", re.I)
SETTLED = re.compile(r"\b(?:(?:was|were|(?:has|have) (?:already )?been|already|previously)\s+paid\b"
                     r"|(?:we|i|we have|i have)\s+paid\b|paid\s+(?:yesterday|out|last week|the contributor)"
                     r"|(?:reward|bounty|payment)\b[^\n]{0,60}\b(?:settled|disbursed|paid in full)"
                     r"|payout (?:sent|completed)|already (?:awarded|claimed)|no longer open)\b"
                     r"|^\s*paid\s+\$\s*\d", re.I | re.M)
NONCASH = re.compile(r"\b(?:USDC|USDT|BTC|ETH|CAD|AUD|GBP|INR|EUR|non[- ]cash|not cash)\b"
                     r"|(?:\b(?:in|via|as|using|only)\s+|[:=]\s*)(?:(?:platform|store|service|cloud)\s+)?"
                     r"(?:credits?|points?|tokens?|vouchers?|gift cards?)\b"
                     r"|\b(?:credits?|points?|tokens?) only\b", re.I)
DENIAL = re.compile(r"\b(?:not (?:being )?(?:offered|available|paying|a bounty|a reward|a paid task)"
                    r"|not payable|no (?:cash|payout|reward)|won't pay|will not pay|cannot pay|never paid)\b", re.I)
QUESTION = re.compile(r"^\s*(?:(?:hi|hello|hey|please)[, ]+)?(?:is|has|was|did|are|can|could|would|will|does|do|when|who)\b"
                      r"[^.!?\n]*\?\s*$", re.I)


def statements(body):
    """Discard quoted examples and fenced blocks before interpreting commands or offers."""
    fence = None
    for line in body.splitlines():
        stripped = line.lstrip()
        if fence:
            if stripped.startswith(fence):
                fence = None
        elif stripped.startswith((chr(96) * 3, "~~~")):
            fence = stripped[:3]
        elif not stripped.startswith((">", '"', "“")):
            yield line


def normalize(record):
    body = "\n".join(statements((record.get("body") or "").replace("**", "")))
    body = MULTILINE.sub(r"\1 ", body)
    result = dict(record, body=SUFFIX.sub(r"USD \1", body))
    if "title" in record:
        result["title"] = SUFFIX.sub(r"USD \1", record["title"])
    return result


def trusted(record):
    user = record.get("user") or {}
    return bool(record.get("author_association") in verify.ROLE
                and user.get("type") == "User" and user.get("login"))


def normalize_comment(event):
    if event["event"] != "commented":
        return event
    record = normalize(event)
    # Preserve comment identity/counts, but never interpret an inquiry as a status update.
    record["body"] = "\n".join(line for line in record["body"].splitlines()
                               if not line.lstrip().startswith(">") and not QUESTION.fullmatch(line))
    return record


def approval_context(text):
    return provenance.APPROVAL.sub("code acceptance", text)


def conditional(text):
    # Code acceptance is distinct from sponsor approval or pending funding.
    return CONDITIONAL.search(approval_context(text))


def checkpoint_comment(event):
    """Keep identity and evidence, not entire discussions unrelated to an offer."""
    body = event["body"]
    markers = (verify.PAY, verify.STOP, verify.UNPAID, verify.RESTRICTED,
               verify.PROPOSAL, NEGATIVE, ENDED, CONDITIONAL, NONCASH, DENIAL,
               boards.TAKEN, SETTLED, REQUEST, SETTLEMENT, MIXED, ALTERNATIVE_ONLY,
               provenance.REPORT, provenance.AWARD, provenance.COST, provenance.PRIZE, provenance.UNRELATED)
    if "$" not in body and "/" not in body and "usd" not in body.lower() and not any(
            marker.search(body) for marker in markers):
        event["body"] = ""
    return event


def audit(item, events, complete, low, high):
    title = item["title"]
    item = normalize(item)
    events = [normalize_comment(e) for e in events]
    records = [item, *(e for e in events if e["event"] == "commented" and trusted(e))]
    scoped, hold = provenance.scope(records)
    row = verify.audit(scoped.get(id(item), item), [scoped.get(id(e), e) for e in events],
                       complete, low, high)
    row["title"] = title
    # Mark request language and units even beyond the audit's 240-character excerpt.
    for record in [item, *events]:
        if record is not item and record["event"] != "commented":
            continue
        text = record.get("title", "") + "\n" + record["body"]
        if boards.TAKEN.search(status_text(text)):
            row["claim_seen"] = True
        context = payment_context(text)
        if (record is item or trusted(record)) and (
                NONCASH.search(context) or FOREIGN.search(context)
                or SETTLEMENT.search(context) or MIXED.search(context) or ALTERNATIVE_ONLY.search(context)):
            row["uncertain_unit"] = True
        if NEGATIVE.search(text) or DENIAL.search(text):
            row["status"] = "check_negative_signal"
        if ENDED.search(text) or SETTLED.search(text):
            row["status"] = "expired_or_withdrawn" if trusted(record) else "unconfirmed_closeout"
        elif conditional(text):
            row["status"] = "funding_uncertain"
        request_title = REQUEST.search(record.get("title", ""))
        if id(record) in scoped:
            copy = scoped[id(record)]
            text = copy.get("title", "") + "\n" + copy["body"]
        for line in text.splitlines():
            if not verify.PRICE.search(line) or line.lstrip().startswith(">"):
                continue
            if (record is item or trusted(record)) and currency(line) != "USD":
                row["uncertain_unit"] = True
            if verify.PAY.search(line) and (request_title or REQUEST.search(line)):
                for entry in row["evidence"]:
                    if entry["url"] == record.get("html_url") and entry["kind"] == "repo_role_amount":
                        entry["kind"] = "mention_only"
                        if row["status"] == "manual_review":
                            row["status"] = "request_or_example"
    if hold:
        row["provenance_hold"] = hold
        row["status"] = hold
        for entry in row["evidence"]:
            if entry["kind"] == "repo_role_amount":
                entry["kind"] = "mention_only"
    if not row.get("uncertain_unit") and any(e["kind"] == "repo_role_amount" for e in row["evidence"]):
        row["currency"] = "USD"
    return row
