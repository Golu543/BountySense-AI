"""Phase 14.6 audit reproductions. No live transport."""
import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import logging

import httpx
import pytest

from backend.app.integrations.github.miner import GitHub
from backend.app.services.miner_query import parse, Unsupported
from backend.app.services.opportunities import task_hits
from backend.tests.test_miner import Fake, issue
from backend.tests.test_phase101 import fake, miner, note, scan, PY
from scripts.phase147_benchmark import ALLOW, BLOCK, check


@pytest.mark.parametrize("text", BLOCK + ALLOW)
def test_parity(text):
    assert check(text, text in ALLOW)


@pytest.mark.parametrize("message", [
    "Not reserved for @alice, only for @bob", "Not assigned to @a but to @b",
    "Payment in shares only", "Payout is in virtual currency", "Equity only",
])
def test_comment_restrictions(message):
    assert not scan(fake(note(1, message)))["opportunities"]
    assert miner(fake(note(1, message))).brief.startswith("No qualifying")


@pytest.mark.parametrize("text,hits", [
    ("Python not required, JavaScript preferred", ["javascript"]),
    ("Python not needed for JavaScript work", ["javascript"]),
    ("Python is not necessary, React is required", ["react"]),
    ("Use Python not JavaScript", ["python"]),
    ("Do not use JavaScript, implement Python", ["python"]),
    ("Python, not only JavaScript, is required", ["javascript", "python"]),
    ("No Python or React", []),
])
def test_skills(text, hits):
    assert task_hits(text, ["python", "javascript", "react"]) == hits


@pytest.mark.parametrize("title", ["Weekly report export fails", "Automated report generation crashes"])
def test_bot_task(title):
    def source():
        return fake(note(1, "Bounty $125"), title=title, body="Python bounty: fix the CSV export",
                    author_association="NONE", user=dict(type="Bot", login="bot"))
    row, = scan(source())["opportunities"]
    assert row["reward_source"].endswith("#issuecomment-1")
    assert miner(source()).brief.startswith("Found 1")


def test_tier_continuation(tmp_path):
    source = Fake(items=[issue(1, title="Python"), issue(2, title="Python",
                  html_url="https://github.com/acme/lib1/issues/2"),
                  issue(3, title="Python", body="Bounty $900 pending approval")])
    db = tmp_path / "tiers.sqlite"
    assert len(scan(source, checks=2, db=db)["opportunities"]) == 2
    assert len(source.timelines) == 2
    assert len(scan(source, checks=2, db=db)["opportunities"]) == 2
    assert len(set(source.timelines)) == len(source.timelines) == 3


@pytest.mark.parametrize("query,minimum", [
    ("Python bounties with fixed rewards and low competition", "0.01"),
    ("Python bounties with fixed rewards above $20 and low competition", "20.01"),
    ("Python bounties above $20 and fixed rewards and low competition", "20.01"),
])
def test_constraints(query, minimum):
    filters = parse(query)
    assert filters.minimum == Decimal(minimum) and filters.low_competition


@pytest.mark.parametrize("query", ["Python bounties and and low competition",
    "Python bounties with fixed hourly rewards", "Python bounties with fixed rewards or equity"])
def test_invalid(query):
    with pytest.raises(Unsupported):
        parse(query)


@pytest.mark.parametrize("headers,expected", [
    ({"github-authentication-token-expiration": "invalid"}, "unverified"),
    ({"github-authentication-token-expiration": "2000-01-01 00:00:00 UTC"}, "unverified"),
    ({"github-authentication-token-expiration": (datetime.now(timezone.utc) +
        timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S UTC")}, "verified"),
    ({"x-oauth-scopes": "not-a-real-scope"}, "unverified"),
    ({"x-oauth-scopes": "repo, read:user"}, "verified"),
    ({}, "unverified"),
])
def test_auth(headers, expected, caplog):
    marker = "synthetic-private"
    def reply(request):
        assert request.headers["authorization"] == "Bearer " + marker
        return httpx.Response(200, headers=headers,
                              json=dict(items=[], total_count=0, incomplete_results=False, message=marker))
    gh = GitHub(httpx.MockTransport(reply), token=marker)
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        asyncio.run(gh.search(PY))
        assert gh.auth == expected
        asyncio.run(gh.search(PY))
        assert gh.auth == "unverified"
    assert marker not in caplog.text


@pytest.mark.parametrize("text,expected", [
    ("Not claimed by Alex; Sam has it", False), ("Assigned: @xyz", False),
    ("Payout: 100% equity", False), ("You will receive equity instead of USD", False),
    ("Equity-based compensation", False), ("Add support for credit card processing", True),
    ("This issue has not been reassigned", True),
])
def test_additional_context(text, expected):
    assert check(text, expected)


@pytest.mark.parametrize("text,hits", [
    ("Use JavaScript, Python not required", ["javascript"]),
    ("Python is not required but React is preferred", ["react"]),
])
def test_independent_clauses(text, hits):
    assert task_hits(text, ["python", "javascript", "react"]) == hits


def test_price_before_language():
    assert parse("Find fixed-price Python bounties with low competition") == parse(
        "Python bounties with low competition")
