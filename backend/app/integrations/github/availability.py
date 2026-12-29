"""Conservative, ordered interpretation of public GitHub issue activity."""
from datetime import datetime, timezone
from decimal import Decimal
import re

from . import boards, offers, provenance, verify
from .storage import digest
from ...services.opportunities import match, score, timestamp, language_roles
from ...services.rank import evaluate

CLAIM = re.compile(r"(?im)^\s*/(?:claim|attempt|start)\b|\b(?:i (?:claim|am claiming)|claiming (?:this|the bounty)|"
                   r"claimed|reserved|taken|claim (?:accepted|confirmed|approved))\b")
RELEASE = re.compile(r"(?im)^\s*/(?:unclaim|release|unassign|withdraw)\b|"
                     r"\b(?:all claims (?:released|expired)|i (?:release|withdraw|drop) my claim|claim (?:has been |has |is |was )?"
                     r"(?:expired|released|withdrawn|cancelled)|unclaimed|available again)\b")
PROPOSAL = re.compile(r"(?im)\bsubmitted (?:my |a )?proposal\b|^\s*#*\s*(?:my )?proposal\b|\bproposal (?:pending|submitted)\b")
WORK = re.compile(r"(?i)\b(?:working on (?:it|this)|implementing|started work|implementation in progress)\b")
INTEREST = re.compile(r"(?i)\b(?:interested|can i (?:work|claim)|please assign|would like to work)\b")
RESTRICT = re.compile(r"(?i)\b(?:employees only|members only|invite[- ]only|(?:us|eu) residents only|"
                      r"(?:only (?:for )?|restricted to |limited to )(?:members|employees|maintainers|"
                      r"(?:[a-z]+ ){0,3}(?:citizens|residents|nationals|contributors from))|"
                      r"(?:citizens|residents|nationals) only|kyc required|must (?:reside|live) in|"
                      r"must be (?:[a-z]+ ){0,3}(?:citizens?|residents?|nationals?))\b")
PAID = re.compile(r"(?i)\b(?:bounty|reward)\s+(?:(?:of )?\$[\d,.]+ )?(?:paid|awarded)\b"
                  r"(?! (?:on|after|upon) (?:merge|acceptance|completion|approval)\b)|"
                  r"\b(?:was|has been|already) (?:sent|transferred)\b|\bpaid in full\b|"
                  r"\b(?:was|already|previously|has been) awarded\b|\b(?:we|i) (?:have )?sent\b"
                  r"[^\n]{0,80}\b(?:bounty|reward|payment|payout)\b|\b(?:payment sent|has been paid|paid to @)")
END = re.compile(r"(?i)\b(?:withdrawn|cancelled|canceled|no longer available|no longer funded)\b")
ASSIGNED = re.compile(r"(?i)\b(?:reassigned|assigned(?=\s*:\s*@)|assigned to|(?:task|ticket|issue|bounty) (?:has |been |is |was |already )*assigned)\b")
UNCERTAIN = re.compile(r"(?i)\b(?:not (?:yet )?(?:paid|confirmed|funded|claimed)|"
                       r"historical (?:reward|bounty)|not (?:awarded|sent|transferred)|no longer open|not (?:a )?cash|may pay|if approved|tentative|"
                       r"pending approval|at our discretion|not guaranteed)\b")
DEADLINE = re.compile(r"(?i)\b(?:bounty expires|reward expires|expires|deadline)\s*(?::|on)?\s*"
                      r"(\d{4}-\d{2}-\d{2})\b")
EXPIRY = re.compile(r"(?i)\b(?:bounty|offer|reward|payout|deadline)\b[: ]*"
                    r"(?:(?:USD |US\$|\$)[\d,.]+ )?(?:has |is |was |already |now )*expired\b")
REINSTATE = re.compile(r"(?i)^\s*(?:reinstated|renewed|restored)\s+(?:bounty|reward)\s+(?:US\$|\$|USD )[\d,.]+\s*$")
SELF_CLAIM = re.compile(r"(?im)^\s*(?:/claim|/attempt|i (?:claim|am claiming)|claiming (?:this|the))\b(?![^\n]*\?)")
IMPLEMENTED = re.compile(r"(?im)\b(?:i (?:have )?implemented|(?:work|task|feature) (?:is|was) (?:already )?implemented|implementation (?:is )?complete)\b")
ACTIVITY = (provenance.ELIGIBILITY, provenance.OUTCOME, EXPIRY, REINSTATE, DEADLINE,
            UNCERTAIN, CLAIM, RELEASE, PROPOSAL, WORK, INTEREST, RESTRICT, PAID, END,
            ASSIGNED, SELF_CLAIM, IMPLEMENTED)


def identity(login):
    return digest(login.casefold()) if isinstance(login, str) and login else None


def citation(item, event):
    url = item["html_url"]
    return event.get("html_url") == f"{url}#issuecomment-{event['id']}"


def activity(item, events, now):
    claims, confirmed, proposals, work, authors = set(), set(), set(), set(), set()
    prs, interest, recent, refs, risks = set(), set(), set(), set(), set()
    blocked = None
    closed = False
    assigned = set()
    declared = set()
    labels = {label["name"].lower() for label in item["labels"]}
    if labels & {"assigned", "claimed", "reserved", "in progress"}:
        risks.add("issue label indicates assignment or reservation")
    if "assigned" in labels:
        declared.add(None)
    opening = offers.normalize(item)["body"]
    owner = item.get("actor_key") or ("issue", item["id"])
    if (item.get("user") or {}).get("type") == "User":
        if SELF_CLAIM.search(opening):
            claims.add(owner)
        if PROPOSAL.search(opening) or re.search(r"(?im)^\s*would you consider\b.*\bbounty\b", opening):
            proposals.add(owner)
        if IMPLEMENTED.search(opening) or re.search(r"(?im)^i(?: am|'m) (?:working on|implementing)\b", opening):
            work.add(owner)
        if offers.trusted(item) and ASSIGNED.search(offers.status_text(opening)):
            declared.add(None)
        if offers.trusted(item):
            for name in re.findall(r"(?im)^\s*claim (?:confirmed|accepted|approved) (?:for )?@([\w-]+)[.! ]*$", opening):
                confirmed.add(identity(name))
    elif SELF_CLAIM.search(opening):
        blocked = "insufficient_evidence"
        risks.add("unconfirmed automated or anonymous claim")
    if claims or work or proposals:
        refs.add(item["html_url"])
        risks.add("contributor activity reported in the opening issue")
    for e in events:
        kind = e["event"]
        if kind in ("closed", "reopened"):
            closed = kind == "closed"
            if not closed:
                risks.add("reopened issue, reconfirm terms")
            continue
        if kind in ("assigned", "unassigned"):
            target = e.get("assignee_key")
            if kind == "assigned":
                assigned.add(target)
            elif target:
                assigned.discard(target)
                declared.discard(target)
            elif len(assigned | declared) == 1:
                assigned.clear()
                declared.clear()
            continue
        if kind == "cross-referenced":
            pr = e["source"]["issue"]
            if pr["state"] == "open":
                if e.get("bot"):
                    risks.add("open automation PR, check overlap")
                    blocked = "insufficient_evidence"
                    continue
                prs.add(pr["html_url"])
                if e.get("actor_key") and not e.get("bot"):
                    authors.add(e["actor_key"])
            continue
        if kind != "commented":
            continue
        text = offers.status_text(offers.normalize_comment(e)["body"])
        actor = e.get("actor_key") or ("unknown", e["id"])
        trusted = offers.trusted(e) and citation(item, e)
        bot = e["user"]["type"] == "Bot"
        if not bot and any(INTEREST.search(line) for line in offers.statements(e["body"])):
            interest.add(actor)
        if not text or not any(p.search(text) for p in ACTIVITY):
            continue
        if citation(item, e):
            refs.add(e["html_url"])
        mentions = {identity(n) for n in re.findall(r"@([\w-]+)", text)}
        if UNCERTAIN.search(offers.approval_context(text)):
            blocked = "insufficient_evidence"
        if RELEASE.search(text):
            if bot:
                risks.add("bot release unconfirmed")
                continue
            # Bind a release to its own clause, never every name in a comment.
            clause = re.split(r"[.!;]\s+", text.strip(), maxsplit=1)[0]
            if re.search(r"[.!;]\s+(?:no\b|not\b|still\b|actually\b)", text, re.I):
                continue
            if "?" in text or re.search(r"\b(?:not|never|no|remains active|still active)\b", clause, re.I):
                continue
            targets = set()
            direct = re.fullmatch(r"(?:the )?(?:claim (?:has been |has |is |was )?"
                                  r"(?:released|expired|withdrawn|cancelled)|/release)"
                                  r"(?: (?:for )?@([\w-]+))?(?: yesterday| today)?[.! ]*", clause, re.I)
            if re.fullmatch(r"/(?:unclaim|release|unassign|withdraw)|i (?:release|withdraw|drop) my claim[.! ]*",
                            clause, re.I):
                targets = {actor}
            elif trusted and direct and direct[1]:
                targets = {identity(direct[1])}
            elif trusted and direct and len(claims | confirmed) == 1:
                targets = claims | confirmed
            elif trusted and re.fullmatch(r"all claims (?:released|expired)[.! ]*", clause, re.I):
                targets = claims | confirmed
            contradicted = {identity(name) for name in re.findall(
                r"@([\w-]+)\s+(?:is |remains? )?(?:still )?active\b", text, re.I)}
            targets -= contradicted
            claims.difference_update(targets)
            if trusted:
                confirmed.difference_update(targets)
            text = RELEASE.sub("", text)
        if ASSIGNED.search(text):
            if trusted:
                declared.update(mentions or {None})
            else:
                blocked = "insufficient_evidence"
        if CLAIM.search(text) or SELF_CLAIM.search(text):
            if bot:
                risks.add("bot claim unconfirmed")
                blocked = "insufficient_evidence"
            elif trusted and not SELF_CLAIM.search(text) and not text.lstrip().startswith("/"):
                confirmed.update(mentions or {actor})
            else:
                claims.add(actor)

        if bot:
            continue
        if PROPOSAL.search(text):
            proposals.add(actor)
        if WORK.search(text) or IMPLEMENTED.search(text):
            work.add(actor)
            if e.get("created_at") and 0 <= (now - datetime.fromisoformat(e["created_at"])).days <= 30:
                recent.add(actor)
    if claims - confirmed:
        risks.add("self-reported claim")
    if confirmed:
        risks.add("repository confirmation of claim")
    if work:
        risks.add("implementation activity reported, not independently verified")
    if closed or (assigned and not item["assignees"]):
        blocked = "conflicting_evidence"
    if item["assignees"] or declared:
        blocked = "assigned"
    if not blocked:
        blocked = ("claimed" if claims or confirmed else "competing_pr" if prs else
                   "proposal_pending" if proposals else "implementation_reported" if work else None)
    return blocked, dict(active_claims=len(claims | confirmed), confirmed_claims=len(confirmed),
                         unique_contributors=len(claims | confirmed | proposals | work | authors),
                         open_prs=sorted(prs), assigned=bool(item["assignees"] or declared),
                         self_reported_claims=len(claims - confirmed), implementation_reports=len(work),
                         recent_implementers=len(recent & work), pending_proposals=len(proposals),
                         interest_signals=len(interest)), refs, risks


def terms(item, events, row, now):
    statuses, refs = set(), set()
    labels = {label["name"].strip().lower() for label in item["labels"]}
    if labels & {"assigned", "claimed", "reserved", "in progress"}:
        statuses.add("assigned" if "assigned" in labels else "claimed")
    if any(verify.RESTRICTED.search(label) or RESTRICT.search(label) for label in labels):
        statuses.add("eligibility_restricted")
    for e in [item, *events]:
        if e is not item and e["event"] != "commented":
            continue
        record = offers.normalize(e) if e is item else offers.normalize_comment(e)
        text = record.get("title", "") + "\n" + record["body"]
        trusted = offers.trusted(e) and (e is item or citation(item, e))
        text = offers.status_text(RELEASE.sub("", text))
        status = None
        for date in DEADLINE.findall(text):
            try:
                if datetime.fromisoformat(date).date() < now.date():
                    statuses.add("expired" if trusted else "insufficient_evidence")
                    if trusted:
                        refs.add(e["html_url"])
            except ValueError:
                statuses.add("insufficient_evidence")
        if verify.RESTRICTED.search(text) or RESTRICT.search(text) or provenance.restricted(text):
            status = "eligibility_restricted"
        elif offers.conditional(text):
            status = "conditional_reward"
        elif UNCERTAIN.search(offers.approval_context(text)):
            status = "insufficient_evidence"
        elif PAID.search(text) or (offers.SETTLED.search(text) and not re.search(
                r"already claimed|no longer open", text, re.I)):
            status = "already_paid"
        elif END.search(text) or offers.DENIAL.search(text) or offers.NEGATIVE.search(text):
            status = "withdrawn"
        elif EXPIRY.search(text):
            status = "expired"
        elif e is item and ASSIGNED.search(text):
            status = "assigned"
        elif e is item and CLAIM.search(text) and not SELF_CLAIM.search(text):
            status = "claimed"
        if status:
            statuses.add(status if trusted else "insufficient_evidence")
            if e is item or citation(item, e):
                refs.add(e["html_url"])
    urls = {item["html_url"]} | {e["html_url"] for e in events
                                   if e["event"] == "commented" and citation(item, e)}
    refs.update(e["url"] for e in row["evidence"] if e["url"] in urls)
    if any(offers.trusted(e) and not citation(item, e) and verify.PRICE.search(e["body"])
           for e in events if e["event"] == "commented"):
        return "insufficient_evidence", refs
    amounts = {Decimal(a) for entry in row["evidence"] if entry["kind"] == "repo_role_amount"
               for a in entry["amounts"]}
    if offers.trusted(item):
        amounts.update(map(Decimal, row["title_amounts"]))
    if len(amounts) > 1 or row["status"] == "conflicting_timeline":
        return "conflicting_evidence", refs
    for status in ("already_paid", "withdrawn", "expired", "conditional_reward",
                   "eligibility_restricted", "assigned", "claimed", "insufficient_evidence"):
        if status in statuses:
            return status, refs
    return None, refs


def decision(item, events, row, now=None):
    """Shared evidence gate for both ranked profiles and Telegraph observations."""
    now = now or datetime.now(timezone.utc)
    state, competition, refs, risks = activity(item, events, now)
    if row["timeline_complete"] and row["status"] != "conflicting_timeline":
        cleaned = list(events)
        reinstated = False
        for i in reversed(range(len(events))):
            e = events[i]
            if e["event"] != "commented":
                continue
            body = offers.normalize_comment(e)["body"].strip()
            trusted = offers.trusted(e) and citation(item, e)
            if trusted and REINSTATE.fullmatch(body):
                reinstated = True
            if (reinstated and trusted and re.fullmatch(
                    r"(?:bounty|reward) (?:is |was )?withdrawn[.! ]*", body, re.I)):
                refs.add(e["html_url"])
                cleaned[i] = dict(e, body="")
            if not state and re.fullmatch(
                    r"(?:bounty|reward) (?:is )?(?:already )?claimed(?: by @[\w-]+)?[.! ]*",
                    body, re.I):
                cleaned[i] = dict(e, body="")
        if cleaned != events:
            events = cleaned
            row = offers.audit(item, events, True, 0, 100000)
    restriction, sources = terms(item, events, row, now)
    return row, restriction, state, competition, refs, risks, sources


def reward_review(item, events, row, offer, lead, profile, advertised):
    if offer:
        amount = Decimal(lead["amount_mentioned"])
        return "within_range" if profile.minimum_reward <= amount <= profile.maximum_reward else "outside_range"
    text = "\n".join([item["title"], offers.normalize(item)["body"], *(
        offers.normalize_comment(e)["body"] for e in events
        if e["event"] == "commented" and offers.trusted(e) and citation(item, e))])
    if re.search(r"\b(?:credits?|vouchers?|gift cards?|reward points?|non[- ]cash)\b", text, re.I):
        return "non_cash"
    if row.get("uncertain_unit") or re.search(r"[€£¥]|\b(?:EUR|GBP|BTC|ETH|USDT|USDC|CAD|INR)\b", text, re.I):
        return "unsupported_or_unclear_currency"
    return "unverified_amount" if advertised or verify.PRICE.search(text) else "missing_evidence"


def assess(item, events, row, profile, fetched, now=None):
    hits, difficulty = match(item, profile)
    row, restriction, state, competition, refs, risks, sources = decision(item, events, row, now)
    reason, lead = evaluate(row, profile.skills, Decimal("0.01"), 100000)
    complete = row["timeline_complete"]
    status = restriction or state
    if row.get("uncertain_unit") or not complete or not lead:
        status = status or "insufficient_evidence"
    if status is None:
        status = "available_for_review"
    offer = lead and not row.get("uncertain_unit") and not restriction
    if row.get("uncertain_unit"):
        risks.add("ambiguous currency or non-cash terms")
    if row["status"] == "conflicting_timeline":
        complete = False
    if offer:
        sources.add(lead["source"])
    if not complete:
        risks.add("incomplete timeline")
    if difficulty == "unknown":
        risks.add("complexity unknown")
    risks.add("payment and personal eligibility unverified")
    advertised = sorted({str(a) for e in row["evidence"] for a in e["amounts"]})
    result = dict(advertised_amounts=advertised, title=item["title"],
                  **language_roles(item["title"] + "\n" + (item["body"] or "")),
                  issue_settlement_mentions=boards.settlement_mentions(offers.normalize(item)["body"]),
                  reward_review=reward_review(item, events, row, offer, lead, profile, advertised),
                  repository=row["repo"], url=item["html_url"],
                  availability=status, competition=competition, matched_skills=hits,
                  difficulty=difficulty, reward=lead["amount_mentioned"] if offer else None,
                  currency=row.get("currency") if offer else None, payment="unverified",
                  reward_source=lead["source"] if offer else None,
                  source_role=lead["source_role"] if offer else None,
                  evidence_sources=sorted({item["html_url"]} | refs | sources | set(competition["open_prs"])),
                  eligibility_restrictions="detected" if restriction == "eligibility_restricted" else "unknown",
                  risk_factors=sorted(risks), last_verified_at=timestamp(fetched) if complete else None,
                  coverage_complete=complete, priority_score=None, breakdown={},
                  next_action="Hold and verify directly with the maintainer.")
    if status != "available_for_review":
        rejection = status if status != "insufficient_evidence" or reason == "ranked" else reason
    elif not hits:
        rejection = "skill_mismatch"
    elif not profile.minimum_reward <= Decimal(result["reward"]) <= profile.maximum_reward:
        rejection = "outside_range"
    elif profile.difficulty == "beginner" and difficulty != "beginner":
        rejection = "beginner_label_missing"
    elif profile.competition == "low" and competition["interest_signals"]:
        rejection = "interest_seen"
    else:
        rejection = None
        score(result, item, profile, lead, row["evidence"])
        result["next_action"] = "Confirm availability, eligibility and payout terms before starting."
    result["reason"] = rejection
    return result
