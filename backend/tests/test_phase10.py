"""Offline public GitHub simulations for v3. No shared runtime state."""
import asyncio
from datetime import datetime, timezone

import httpx
import pytest

from backend.app.api import miner
from backend.app.integrations.github import availability, offers
from backend.app.integrations.github.miner import GitHub, merge_events, public_events
from backend.app.integrations.github.storage import Store
from backend.app.services.opportunities import Profile, SKILLS
from backend.app.services.telegraph import BountyProvider
from backend.tests.test_miner import Fake, issue, comment

TASK = issue(title="Python FastAPI parser", created_at="2026-12-20T00:00:00Z")
PROFILE = Profile(skills=["python", "fastapi"])
NOW = datetime(2026, 12, 27, tzinfo=timezone.utc)


def note(n, body, name="one", role="NONE", kind="User"):
    return dict(comment(TASK, body), id=n, author_association=role,
                html_url=TASK["html_url"] + f"#issuecomment-{n}",
                user=dict(login=name, type=kind), created_at=TASK["updated_at"])


def pr(state="open"):
    return dict(event="cross-referenced", source=dict(issue=dict(
        html_url="https://github.com/acme/lib1/pull/5", state=state,
        user={"type": "User", "login": "two"})))


def review(events=(), task=TASK, complete=True, profile=PROFILE):
    events = merge_events([], public_events(list(events)))
    row = offers.audit(task, events, complete, 0, 100000)
    return availability.assess(task, events, row, profile, NOW.timestamp(), NOW)


@pytest.mark.parametrize("text,status", [
    ("Bounty $125 already paid", "already_paid"),
    ("Bounty $125 if funded", "conditional_reward"),
    ("Bounty $125 withdrawn", "withdrawn"),
    ("Bounty $125 expired", "expired"),
    ("Bounty $125, employees only", "eligibility_restricted"),
    ("Bounty $125 in credits", "insufficient_evidence"),
    ("Bounty $125\nReward $150", "conflicting_evidence"),
    ("Bounty $125", "available_for_review"),
])
def test_terms(text, status):
    row = review(task=dict(TASK, body=text))
    assert row["availability"] == status
    assert bool(row["breakdown"]) == (status == "available_for_review")


def test_claims_are_scoped_and_deduplicated():
    events = [note(1, "/claim"), note(2, "/claim"), note(3, "/claim", "two")]
    assert review(events)["competition"]["active_claims"] == 2
    events.append(note(4, "/unclaim"))
    row = review(events)
    assert row["availability"] == "claimed"
    assert row["competition"]["unique_contributors"] == 1
    events.append(note(5, "Claim expired", "admin", "MEMBER"))
    assert review(events)["availability"] == "available_for_review"


def test_reopening_does_not_erase_payment_or_claims():
    state = [dict(event="closed", id=20), dict(event="reopened", id=21)]
    assert review(state)["availability"] == "available_for_review"
    assert review([note(1, "/claim"), *state])["availability"] == "claimed"
    assert review([note(1, "Already paid", role="OWNER"), *state])["availability"] == "already_paid"
    assert review(state[:1])["availability"] == "conflicting_evidence"


def test_assignments_and_reassignment():
    state = [dict(event="assigned", id=1), dict(event="unassigned", id=2)]
    assert review(state)["availability"] == "available_for_review"
    state.append(dict(event="assigned", id=3))
    assert review(state)["availability"] == "conflicting_evidence"
    assert review(state, dict(TASK, assignees=[True]))["availability"] == "assigned"


def test_untrusted_confirmation_and_bot():
    task = dict(TASK, body="")
    assert review([note(1, "Reward $150")], task)["reason"]
    assert review([note(1, "Reward $150", kind="Bot", role="MEMBER")], task)["reason"]
    row = review([note(1, "Claim confirmed", kind="Bot")])
    assert row["availability"] == "insufficient_evidence"
    assert row["competition"]["unique_contributors"] == 0
    assert review([note(1, "Reward $150", role="OWNER")], task)["reward_source"].endswith("-1")


def test_multiple_signals_same_contributor():
    row = review([pr(), pr(), note(1, "# Proposal", "two"), note(2, "Working on this", "two")])
    assert row["availability"] == "competing_pr"
    c = row["competition"]
    assert len(c["open_prs"]) == c["unique_contributors"] == c["recent_implementers"] == 1
    assert review([note(1, "# Proposal")])["availability"] == "proposal_pending"
    assert review([pr("closed")])["availability"] == "available_for_review"


def test_interest_is_not_a_claim():
    events = [note(1, "Can I work on this?")]
    assert review(events)["availability"] == "available_for_review"
    assert review(events, profile=Profile(skills=["python"], competition="low"))["reason"] == "interest_seen"


def test_gates_and_scoring():
    assert review(complete=False)["last_verified_at"] is None
    assert review(task=dict(TASK, title="React"))["reason"] == "skill_mismatch"
    row = review()
    assert row["priority_score"] == sum(row["breakdown"].values())
    assert row["priority_score"] > review(task=dict(TASK, title="Python"))["priority_score"]
    for skill in SKILLS:
        assert review(task=dict(TASK, title=skill), profile=Profile(skills=[skill]))["matched_skills"] == [skill]


def post(monkeypatch, upstream, **kwargs):
    monkeypatch.setattr(miner, "provider", BountyProvider(GitHub(httpx.MockTransport(upstream))))
    async def request():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=miner.app),
                                     base_url="http://test") as client:
            return await client.post("/v3/opportunities", json={"skills": ["Python"], **kwargs})
    return asyncio.run(request())


@pytest.mark.parametrize("bad", [dict(skills=[]), dict(skills=["x"]), dict(skills=["AI","ai"]),
                                  dict(currency="EUR"), dict(limit=True), dict(minimum_reward=True),
                                  dict(maximum_reward=1, minimum_reward=2), dict(extra=5)])
def test_validation(monkeypatch, bad):
    assert post(monkeypatch, Fake(), **bad).status_code == 422


def test_http(monkeypatch):
    fake = Fake(items=[TASK, TASK])
    response = post(monkeypatch, fake)
    assert response.status_code == 200
    result = response.json()
    assert len(fake.queries) == 3
    assert result["coverage"]["discovered"] == 1
    assert result["opportunities"][0]["reward"] == "150"
    assert post(monkeypatch, Fake(bad=httpx.Response(429))).status_code == 503
    assert post(monkeypatch, Fake(bad=httpx.ReadTimeout("timeout"))).status_code == 504
    assert post(monkeypatch, Fake(bad=httpx.Response(200, json={}))).status_code == 502


def test_persistent_profile(tmp_path):
    path = tmp_path / "test.db"
    fake = Fake(items=[dict(TASK, comments=2)], events=[note(1, "/claim")], more=True)
    def scan():
        return asyncio.run(GitHub(httpx.MockTransport(fake), store=Store(path)).search(PROFILE))
    assert not scan().matches
    fake.more = False
    fake.events = [note(1, "/claim"), note(2, "/unclaim")]
    assert scan().matches
    assert scan().matches
    assert fake.pages == ["1", "2"]
    with Store(path).transaction() as db:
        db.execute("UPDATE cache SET at=0")
    fake.items = [dict(TASK, body="Bounty withdrawn", updated_at="2026-12-28T00:00:00Z")]
    assert not scan().matches
    with Store(path).transaction() as db:
        db.execute("UPDATE cache SET at=0")
    fake.items = [TASK]
    assert "stale or conflicting revision" in scan().failures


def test_maintainer_releases_named_claim_only():
    events = [note(1, "Bounty claimed by @two", role="MEMBER"),
              note(2, "Claim released @two", "third")]
    assert review(events)["competition"]["confirmed_claims"] == 1
    events.append(note(3, "Claim released @two", "admin", "OWNER"))
    assert review(events)["availability"] == "available_for_review"
    events.append(note(4, "Bounty withdrawn", role="OWNER"))
    assert review(events)["availability"] == "withdrawn"


def test_expiry_and_inconsistent_source():
    assert review(task=dict(TASK, body="Bounty $150 expires 2026-12-26"))["availability"] == "expired"
    assert review(task=dict(TASK, body="Bounty $150 not yet paid"))["reason"]
    fake = dict(note(1, "Reward $150", role="MEMBER"), html_url=TASK["html_url"] + "#issuecomment-2")
    assert review([fake], dict(TASK, body=""))["reason"]
    assert review(task=dict(TASK, body="Language: Rust\nBounty $150"))["reason"] == "skill_mismatch"


def test_bot_pr_and_legacy_upgrade(tmp_path):
    event = pr()
    event["source"]["issue"]["user"]["type"] = "Bot"
    row = review([event])
    assert not row["competition"]["open_prs"] and row["reason"]
    from backend.app.integrations.github.storage import digest
    store = Store(tmp_path / "test.db")
    store.revisions({1: (100, "test")})
    legacy = digest([])
    assert store.confirm_timeline(1, legacy)
    assert store.confirm_timeline(1, legacy + ":first")
    assert not store.confirm_timeline(1, legacy + ":different")
    assert not store.confirm_timeline(1, legacy)


def test_assigned_and_board_queries(monkeypatch):
    upstream = Fake(items=[dict(TASK, assignees=[True])])
    data = post(monkeypatch, upstream).json()
    assert data["held"][0]["availability"] == "assigned"
    assert not upstream.timelines and data["coverage"]["verified"] == 0
    assert any("BOUNTIES.md" in q for q in upstream.queries)
    upstream = Fake()
    post(monkeypatch, upstream, skills=["TypeScript"])
    assert any("repo:Expensify/App" in q for q in upstream.queries)
