"""Offline end-to-end benchmark with fixed expectations independent of product classifiers."""
import asyncio
from copy import deepcopy
from datetime import datetime, timezone

import httpx

from backend.app.integrations.github.miner import GitHub
from backend.app.services.opportunities import Profile, report

ROOT = "https://github.com/example/parser/issues/"
CASES = [
    ("Bounty $240", "", "available_for_review"),
    ("Bounty $240", "/claim", "claimed"),
    ("Bounty $240", "Bounty withdrawn", "withdrawn"),
    ("Bounty $240", "Already paid", "already_paid"),
    ("Bounty $240 pending funding", "", "conditional_reward"),
    ("Bounty $240", "Reward $300", "conflicting_evidence"),
    ("Bounty $240", "Bounty expired", "expired"),
    ("Bounty $240", "# Proposal", "proposal_pending"),
    ("Bounty $240", "Internal only", "eligibility_restricted"),
    ("No offer", "", "insufficient_evidence"),
]


def replay(request):
    if request.method != "GET" or "authorization" in request.headers:
        raise AssertionError("Unexpected outbound operation")
    if request.url.path == "/search/issues":
        items = [dict(id=n, title="Python parser", body=body, state="open", labels=[],
                      comments=int(bool(text)), html_url=ROOT + str(n), assignees=[],
                      updated_at="2025-01-01T00:00:00Z", created_at="2025-01-01T00:00:00Z",
                      user=dict(login="maintainer", type="User"), author_association="OWNER")
                 for n, (body, text, _) in enumerate(CASES, 1)]
        return httpx.Response(200, json=dict(total_count=len(items), items=items, incomplete_results=False))
    number = request.url.path.split("/")[-2]
    body = CASES[int(number) - 1][1]
    events = [dict(event="commented", id=7, body=body, user=dict(login="reviewer", type="User"),
                   author_association="MEMBER", html_url=ROOT + number + "#issuecomment-7")] if body else []
    return httpx.Response(200, json=events)


def check_row(row, number, status, *, reason, score=None, claims=0, proposals=0, comments=()):
    url = ROOT + str(number)
    if (row["url"], row["availability"], row["reason"], row["coverage_complete"],
            row["eligibility_restrictions"], row["payment"]) != (
            url, status, reason, True, "detected" if number == 9 else "unknown", "unverified"):
        raise AssertionError("Status, eligibility, reason or coverage mismatch")
    sources = [url] + [f"{url}#issuecomment-{n}" for n in comments]
    if row["evidence_sources"] != sources:
        raise AssertionError("Evidence provenance mismatch")
    stamp = datetime.fromisoformat(row["last_verified_at"])
    if stamp.tzinfo is None or not 0 <= (datetime.now(timezone.utc) - stamp).total_seconds() < 120:
        raise AssertionError("Stale or invalid verification")
    if row["competition"] != dict(active_claims=claims, confirmed_claims=0,
                                  self_reported_claims=claims, implementation_reports=0,
                                  unique_contributors=claims + proposals, open_prs=[], assigned=False,
                                  recent_implementers=0, pending_proposals=proposals, interest_signals=0):
        raise AssertionError("Competition mismatch")
    if row["priority_score"] != score:
        raise AssertionError("Incorrect priority")
    if score is None:
        if row["breakdown"]:
            raise AssertionError("Held issue scored")
        return
    expected = dict(skills=40, evidence=25 if score == 84 else 22, competition=15,
                    complexity=4, freshness=0)
    if row["breakdown"] != expected or score != sum(expected.values()) or not 0 <= score <= 100:
        raise AssertionError("Score components mismatch")
    if (row["reward"], row["currency"], row["reward_source"], row["source_role"]) != (
            "240", "USD", url, "OWNER" if score == 84 else "MEMBER"):
        raise AssertionError("Reward attribution mismatch")


def check(data):
    rows = data["opportunities"] + data["held"]
    actual = {r["url"]: r["availability"] for r in rows}
    expected = {ROOT + str(i): case[2] for i, case in enumerate(CASES, 1)}
    if actual != expected or len(rows) != len(expected):
        raise AssertionError("Incorrect status or deduplication")
    for row in rows:
        n = int(row["url"].split("/")[-1])
        status = expected[row["url"]]
        reason = {1: None, 10: "unclear_or_conflicting"}.get(n, status)
        check_row(row, n, status, reason=reason, score=84 if n == 1 else None,
                  claims=int(n == 2), proposals=int(n == 8), comments=() if n in (1, 5, 10) else (7,))
    winner, = data["opportunities"]
    if (winner["url"], winner["reward"], winner["currency"], winner["reward_source"],
        winner["evidence_sources"], winner["matched_skills"], winner["payment"]) != (
            ROOT + "1", "240", "USD", ROOT + "1", [ROOT + "1"], ["python"], "unverified"):
        raise AssertionError("Incorrect offer or provenance")
    if any(r["priority_score"] is not None for r in data["held"]):
        raise AssertionError("Held issue scored")
    if data["coverage"]["verified"] != 10 or not data["coverage"]["complete"]:
        raise AssertionError("Incorrect coverage")


def transitions(request):
    """One active claim after a targeted release and two differently scored offers."""
    if request.url.path == "/search/issues":
        items = replay(request).json()["items"][:3]
        items[0]["author_association"] = "MEMBER"
        items[1]["comments"] = 3
        items[2]["comments"] = 2
        return httpx.Response(200, json=dict(items=items, total_count=3, incomplete_results=False))
    n = int(request.url.path.split("/")[-2])
    actions = {1: [], 2: [("a", "/claim"), ("b", "/claim"), ("admin", "Claim released @a")],
               3: [("a", "/claim"), ("a", "/unclaim")]}[n]
    events = [dict(event="commented", id=i, body=body, user=dict(login=name, type="User"),
                   author_association="OWNER" if name == "admin" else "NONE",
                   html_url=f"{ROOT}{n}#issuecomment-{i}")
              for i, (name, body) in enumerate(actions, 1)]
    return httpx.Response(200, json=events)


def check_transitions(data):
    if [row["url"] for row in data["opportunities"]] != [ROOT + "3", ROOT + "1"]:
        raise AssertionError("Incorrect ranking order")
    first, second = data["opportunities"]
    check_row(first, 3, "available_for_review", reason=None, score=84, comments=(1, 2))
    check_row(second, 1, "available_for_review", reason=None, score=81)
    if len(data["held"]) != 1:
        raise AssertionError("Missing claim")
    check_row(data["held"][0], 2, "claimed", reason="claimed", claims=1, comments=(1, 2, 3))


def mutations(data, extra):
    tests = [
        ("score", 1, dict(priority_score=999)),
        ("eligibility", 1, dict(eligibility_restrictions="detected")),
        ("incomplete", 1, dict(coverage_complete=False)),
        ("reason", 2, dict(reason=None)),
        ("amount", 1, dict(reward="250")),
        ("currency", 1, dict(currency="HKD")),
        ("citation", 1, dict(reward_source=ROOT + "7")),
        ("stale verification", 1, dict(last_verified_at="2000-01-01T00:00:00+00:00")),
        ("stale withdrawal", 3, dict(availability="available_for_review", reason=None)),
        ("claim release", 2, {}),
        ("order", 0, {}),
    ]
    for name, number, patch in tests:
        extended = name in ("claim release", "order")
        changed = deepcopy(extra if extended else data)
        if name == "order":
            changed["opportunities"].reverse()
        else:
            row = next(r for r in changed["opportunities"] + changed["held"]
                       if r["url"] == ROOT + str(number))
            row.update(patch)
            if name == "claim release":
                row["competition"]["active_claims"] = 0
            if name == "stale withdrawal":
                changed["held"].remove(row)
                changed["opportunities"].append(row)
        try:
            (check_transitions if extended else check)(changed)
        except AssertionError:
            continue
        raise AssertionError(f"Undetected mutation: {name}")
    return len(tests)


async def run():
    gh = GitHub(httpx.MockTransport(replay), checks=10)
    profile = Profile(skills=["python"], minimum_reward=100)
    data = report(await gh.search(profile))
    check(data)
    if gh.stats["core_calls"] != 10 or gh.stats["search_calls"] != 3:
        raise AssertionError("Request budget")
    extra = report(await GitHub(httpx.MockTransport(transitions)).search(profile))
    check_transitions(extra)
    detected = mutations(data, extra)
    print(f"Synthetic Phase 10: 10/10 original cases, 3/3 transition cases, {detected} mutations detected.")
    return detected


if __name__ == "__main__":
    asyncio.run(run())
