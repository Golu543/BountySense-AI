"""Phase 11.1. Offline discovery, evidence and scheduling regressions."""
import base64
from collections import Counter
from decimal import Decimal

import httpx
import pytest

from backend.app.services.miner_query import parse, Unsupported
from backend.app.services.opportunities import Profile, task_hits, language_roles
from backend.app.services.public_search import route
from backend.tests.test_miner import Fake, issue
from backend.tests.test_phase101 import fake, scan, note, miner


@pytest.mark.parametrize("query,language,skill,low,high,easy,quiet", [
    ("Find Python open source bounties with rewards above $50", "python", None, "50.01", "100000", False, False),
    ("Find Python open source bounties above $50", "python", None, "50.01", "100000", False, False),
    ("Show me paid React issues", None, "react", ".01", "100000", False, False),
    ("Find beginner-friendly Python tasks", "python", None, ".01", "100000", True, False),
    ("Find Django bounties between $50 and $500", None, "django", "50", "500", False, False),
    ("I know Python and FastAPI. Find suitable bounties.", "python", "fastapi", ".01", "100000", False, False),
    ("Show low competition TypeScript opportunities", "typescript", None, ".01", "100000", False, True),
])
def test_intents(query, language, skill, low, high, easy, quiet):
    assert route(query).category in {"bounty", "developer"}
    p = parse(query)
    assert (p.language, p.skill, p.minimum, p.maximum, p.beginner, p.low_competition) == (
        language, skill, Decimal(low), Decimal(high), easy, quiet)


@pytest.mark.parametrize("text", ["Python tasks with rewards above $50 CAD", "Python or Rust tasks",
                                  "I know Python and Rust. Find suitable bounties.",
                                  "Python tasks above $50 under $90", "React tasks without tests"])
def test_unknown_constraints(text):
    with pytest.raises(Unsupported):
        route(text)


def test_rotation_and_restart(tmp_path):
    upstream = Fake(items=[issue(i, title="Python task", html_url=f"https://github.com/x/{repo}/issues/{i}")
                           for i, repo in enumerate("aaaaaaaaaabbbbbccccc", 1)])
    for n in (6, 12, 18, 20):
        data = scan(upstream, checks=6, db=tmp_path / "rotation.db")
        assert data["coverage"]["pending"] == 20 - n
        assert len(set(upstream.timelines)) == len(upstream.timelines) == n
        if n <= 12:
            assert Counter(t.split("/")[3] for t in upstream.timelines) == dict(a=n//3, b=n//3, c=n//3)


def test_board_claim_and_open_prs_are_independent():
    raw = b"Payment via BTC/LN\n## Currently open\n### " + bytes([96]) + b"[bounty] example-task" + bytes([96]) + b" - $250\n"
    board = "https://github.com/acme/lib1/blob/main/BOUNTIES.md"
    events = [dict(event="cross-referenced", source=dict(issue=dict(
        html_url=f"https://github.com/acme/lib1/pull/{n}", state="open"))) for n in range(5, 9)]
    upstream = fake(*events, title="[bounty] example-task", author_association="NONE",
                    body="Claiming the example-task bounty from BOUNTIES.md ($250).\n"
                         "The work is already implemented and verified. Python tests.")
    def handle(request):
        if request.url.path.endswith("/BOUNTIES.md"):
            return httpx.Response(200, json=dict(type="file", path="BOUNTIES.md", encoding="base64",
                size=len(raw), content=base64.b64encode(raw).decode(), html_url=board))
        return upstream(request)
    data = scan(handle, diversify=True)
    row, = data["held"]
    assert row["availability"] == "claimed" and row["reward"] is None
    assert row["board_advertisement"] == dict(amount="250", unit="$", source=board+"#L3",
                                              settlement_mentions=["Bitcoin", "Lightning"])
    assert not data["opportunities"] and not data["board_references"]
    c = row["competition"]
    assert (c["active_claims"], c["confirmed_claims"], c["implementation_reports"]) == (1, 0, 1)
    assert len(c["open_prs"]) == 4 and set(c["open_prs"]).issubset(row["evidence_sources"])


def test_opening_claim_release_and_bot():
    fields = dict(body="Claiming the repair bounty.", author_association="NONE")
    row, = scan(fake(note(1, "/unclaim", "dev", "NONE"), **fields))["held"]
    assert not row["competition"]["active_claims"]
    row, = scan(fake(user=dict(type="Bot", login="bot"), **fields))["held"]
    assert not row["competition"]["active_claims"]


def test_work_is_not_proposal():
    row, = scan(fake(note(1, "I am working on this", "dev", "NONE")))["held"]
    assert row["availability"] == "implementation_reported"
    assert row["competition"]["implementation_reports"] == 1 and not row["competition"]["pending_proposals"]
    assert row["url"] + "#issuecomment-1" in row["evidence_sources"]


def test_confirmation_does_not_double_count_opening_claim():
    row, = scan(fake(note(1, "Claim confirmed @dev"), author_association="NONE",
                     body="Claiming the task bounty. Payment rail: Ko-fi."))["held"]
    c = row["competition"]
    assert (c["active_claims"], c["confirmed_claims"], c["self_reported_claims"]) == (1, 1, 0)
    assert row["issue_settlement_mentions"] == ["Ko-fi"] and row["currency"] is None
    assert row["url"] + "#issuecomment-1" in row["evidence_sources"]


def test_assignment_and_label_have_source():
    for change in ({"assignees": [{"login": "dev"}]}, {"labels": [{"name": "assigned"}]}):
        row, = scan(fake(**change))["held"]
        assert row["competition"]["assigned"] and row["availability"] == "assigned"
        assert row["url"] in row["evidence_sources"]


def test_proposal_question_not_confirmed():
    row, = scan(fake(author_association="NONE", body="Would you consider a Python simulation for the $25 port bounty?"))["held"]
    assert row["availability"] == "proposal_pending" and row["competition"]["pending_proposals"] == 1
    assert not row["reward"] and not row["competition"]["confirmed_claims"]


@pytest.mark.parametrize("body,kind", [
    ("Bounty $10", "outside_range"), ("Bounty $0", "unverified_amount"),
    ("Bounty $150 in credits", "non_cash"), ("Bounty $150 CAD", "unsupported_or_unclear_currency"),
    ("Help wanted", "missing_evidence"),
])
def test_held_reward_context(body, kind):
    row, = scan(fake(body=body), Profile(skills=["python"], minimum_reward=20, maximum_reward=2000))["held"]
    assert row["reward_review"] == kind and row["payment"] == "unverified"
    assert (row["currency"] == "USD") == (kind == "outside_range")


def test_port_direction():
    assert language_roles("Port the library from Python to Rust")["target_languages"] == ["rust"]
    text = "Port a Python application to Lateralus"
    assert language_roles(text) == dict(source_languages=["python"], target_languages=["lateralus"],
                                        related_skills=["python"])
    assert task_hits(text, ["python"]) == []
    assert task_hits("Port a React app to Python", ["python", "react"]) == ["python"]
    assert not scan(fake(title=text))["opportunities"]
    assert miner(fake(title=text)).brief.startswith("No qualifying")
