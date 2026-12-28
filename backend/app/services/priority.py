"""Review priority is a heuristic, never a probability or payment assurance."""
from datetime import datetime, timezone

from .rank import skill_hits


def explain(lead, item, filters, now=None, evidence=()):
    now = now or datetime.now(timezone.utc)
    # A generic updated_at can be a bot bump. Prefer the actual cited offer.
    dates = [e.get("date") for e in evidence if e["kind"] == "repo_role_amount"
             and e["url"] == lead["source"]]
    dates.append(item.get("created_at"))
    if not item.get("created_at") and item["comments"] == 0:
        dates.append(item["updated_at"])
    valid = []
    for value in filter(None, dates):
        stamp = datetime.fromisoformat(value)
        if stamp.tzinfo and stamp <= now:
            valid.append(stamp)
    updated = max(valid, default=None)
    age = (now - updated).days if updated else -1
    freshness = 10 if 0 <= age <= 7 else 5 if 8 <= age <= 30 else 0
    hits = skill_hits(item["title"] + "\n" + (item.get("body") or ""),
                      [filters.skill or "", filters.language or ""])
    parts = lead["breakdown"]
    parts["skills"] = min(20, 10 * len(hits))
    parts["freshness"] = freshness
    lead.update(priority=sum(parts.values()), matched_skills=hits,
                evidence="explicit repository statement, complete timeline",
                updated=updated.date().isoformat() if updated else "unknown",
                high_competition=lead["open_prs_seen"] >= 2 or lead["proposal_signals"] >= 3)


def classification(reason, row=None):
    if reason in ("possible_repost", "assigned_review", "competition_seen"):
        return {"possible_repost": "potential aggregator or repost",
                "assigned_review": "already assigned", "competition_seen": "competition observed"}[reason]
    if reason in ("unpaid_signal", "unpaid"):
        return "unpaid contribution"
    if reason == "expired_or_withdrawn":
        return "expired or withdrawn"
    if reason in ("request_or_example", "proposal_or_claim", "missing_citation"):
        return "maintainer confirmation required"
    if reason == "unclear_or_conflicting" and row:
        if not row["evidence"]:
            return "insufficient evidence"
        if all(e["kind"] == "mention_only" for e in row["evidence"]):
            return "maintainer confirmation required"
    if reason in ("unclear_or_conflicting", "conflicting_amount", "ambiguous_reward_unit"):
        return "ambiguous reward"
    return reason.replace("_", " ")
