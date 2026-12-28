from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from backend.app.integrations.github.verify import audit, review, search


def issue(n=1, **changes):
    return dict(
        dict(
            id=n,
            title="Fix notifications",
            state="open",
            body="**Bounty:** $100.",
            comments=0,
            html_url=f"https://github.com/team/demo/issues/{n}",
            user={"type": "User", "login": "dev"},
            author_association="OWNER",
        ),
        **changes,
    )


def comment(text, role="MEMBER"):
    return dict(
        id=3,
        event="commented",
        body=text,
        author_association=role,
        user={"login": "reviewer", "type": "User"},
        html_url="https://github.com/team/demo/issues/1#issuecomment-3",
    )


def response(data, more=False, status=200):
    return SimpleNamespace(
        status_code=status, json=lambda: data, links={"next": {}} if more else {}
    )


def test_evidence():
    row = audit(issue(body=None, comments=1), [comment("Reward: USD 200")])
    assert row["status"] == "manual_review"
    assert row["payment"] == "unverified"
    assert row["evidence"][0]["url"].endswith("#issuecomment-3")


@pytest.mark.parametrize(
    "body",
    [
        "Compensation: none",
        "**Compensation:** none",
        "Bounty: $0",
        "Bounty $250 cancelled",
        "No payment",
    ],
)
def test_negative(body):
    assert audit(issue(body=body), [])["status"] in {
        "check_negative_signal",
        "unpaid_signal",
    }


@pytest.mark.parametrize(
    "body",
    [
        "Bounty $50-$150",
        "Can we pay $150?",
        "Bounty proposal $200",
        "Reward $150 USDC",
        "Bounty $7.47274e+51",
        "> Bounty $100",
        "Pay $50 or $90",
        "Reward $1010",
        "Server cost $130",
    ],
)
def test_unclear(body):
    assert audit(issue(body=body), [])["status"] != "manual_review"


def test_untrusted():
    assert audit(issue(author_association="NONE"), [])["status"] != "manual_review"
    assert audit(issue(user={"type": "Bot"}), [])["status"] != "manual_review"


def test_conflict_and_retraction():
    assert (
        audit(issue(), [comment("Bounty $200")])["status"] == "unclear_or_conflicting"
    )
    assert (
        audit(issue(), [comment("External contributors are not eligible")])["status"]
        == "check_negative_signal"
    )


def test_cross_references():
    def event(url, state):
        return {
            "event": "cross-referenced",
            "source": {"issue": {"html_url": url, "state": state}},
        }

    pr = event("https://github.com/team/fork/pull/1", "open")
    row = audit(
        issue(),
        [
            pr,
            pr,
            event("https://github.com/team/demo/pull/2", "closed"),
            event("https://github.com/team/demo/issues/2", "open"),
            comment("## Proposal", "NONE"),
        ],
    )
    assert row["open_prs_seen"] == 1 and len(row["linked_prs"]) == 2
    assert row["proposal_signals"] == 1 and row["competing_prs"] is None


def test_incomplete():
    assert audit(issue(comments=3), [])["status"] == "incomplete"
    assert audit(issue(), [], False)["status"] == "incomplete"


@pytest.mark.parametrize("status", [403, 429, 503])
def test_api_limits(status):
    s = Mock()
    s.get.return_value = response([], status=status)
    data = review(s, [issue(), issue(2)])
    assert data["warnings"] and not data["manual_review"] and s.get.call_count == 1


def test_paginate():
    s = Mock()
    s.get.side_effect = [response([], True), response([comment("Already paid")])]
    assert review(s, [issue()])["results"][0]["status"] == "check_negative_signal"


def test_dedup():
    s = Mock()
    s.get.side_effect = [
        response({"items": [issue()]}, True),
        response({"items": [issue()], "incomplete_results": True}),
    ]
    items, warnings = search(s, "Python", 2, False)
    assert len(items) == 1 and warnings


def test_cap():
    s = Mock()
    s.get.return_value = response([], True)
    result = review(
        s,
        [issue(), issue(2), issue(3, body="**Compensation:** none")],
        limit=1,
        depth=1,
    )
    assert result["checked"] == 1 and result["skipped_counts"] == {
        "check_negative_signal": 1
    }
    assert not result["manual_review"]
