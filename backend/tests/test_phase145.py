"""Deterministic regression checks. All upstream requests use local fixtures."""
import asyncio
import json
import logging
from decimal import Decimal

import httpx
import pytest

from backend.app.integrations.github.miner import GitHub
from backend.app.services.miner_query import Unsupported, parse
from backend.app.services.opportunities import Profile, task_hits
from backend.app.services.public_search import route
from backend.tests.test_miner import Fake, issue
from backend.tests.test_phase101 import fake, miner, note, scan

QUERY = "Find open Python bounties with fixed rewards above $20 and low competition"


@pytest.mark.parametrize("text", [
    "All rights reserved.", "Fix reserved keywords in Python", "Time taken: 2s",
    "The fix is not assigned to anybody.", "The task is not reserved.",
    "The variable is assigned to the cache.", "No one has claimed this task.",
    "Fix credit card logic", "Fix credit card validation",
])
def test_technical(text):
    data = dict(body="Bounty $125\n" + text)
    assert scan(fake(**data))["opportunities"]
    assert miner(fake(**data)).brief.startswith("Found")


@pytest.mark.parametrize("text", [
    "Assigned to @dev", "Bounty reserved for @someone", "This has been taken",
    "Task claimed", "Not assigned to @alex, but reserved for @pat",
    "The task is assigned", "Already claimed", "Bounty $125 in credits",
    "Payment is in store credit", "Payout in credit card points",
])
def test_blocked(text):
    assert not scan(fake(body="Reward $125\n" + text))["opportunities"]


def test_comment_scope():
    assert scan(fake(note(1, "All rights reserved.")))["opportunities"]
    assert not scan(fake(note(1, "/claim", "other", "NONE"),
                         note(2, "Not assigned to anybody.")))["opportunities"]


@pytest.mark.parametrize("text,expected", [
    ("Implement in Python, not JavaScript.", ["python"]),
    ("Not Python, use JavaScript.", ["javascript"]),
    ("Do not use Python or JavaScript.", []),
    ("Python is not required.", []),
    ("Implement Python and JavaScript.", ["javascript", "python"]),
])
def test_task(text, expected):
    assert task_hits(text, ["python", "javascript"]) == expected


def test_fixed():
    assert route(QUERY).category == "bounty"
    filters = parse(QUERY)
    assert filters.minimum == Decimal("20.01") and filters.language == "python" and filters.low_competition


@pytest.mark.parametrize("q", ["Python bounties and", "Python and Rust bounties",
    "Python bounties with fixed hourly rewards", "Python bounties and no tests",
    "Python bounties above $20 and below $200", "Python bounties and and low competition"])
def test_unsupported(q):
    with pytest.raises(Unsupported):
        parse(q)


@pytest.mark.parametrize("title", ["Dependency Dashboard", "Weekly dependency report", "Automated report"])
def test_bot_noise(title):
    source = fake(title=title, body="Update Python dependencies", user=dict(type="Bot", login="bot"),
                  author_association="NONE", comments=3)
    assert not scan(source)["opportunities"]
    assert not source.timelines


def test_bot_and_comment_discovery():
    for body in ["Python patch", "Python bounty $125"]:
        data = fake(note(1, "Reward $125"), title="Python fix", body=body,
                    author_association="NONE", user=dict(type="Bot", login="bot"))
        row, = scan(data)["opportunities"]
        assert row["reward_source"].endswith("#issuecomment-1")
    assert not scan(fake(user=dict(type="Bot", login="bot")))["opportunities"]


def test_priority():
    from scripts.phase145_benchmark import measure
    result = measure()
    assert result["cases"] == result["correct"] and not result["noise_calls"]


def test_streams():
    for terms in (Profile(skills=["python"]), parse(QUERY)):
        queries = GitHub(diversify=True).queries(terms)
        assert len(set(queries)) == len(queries) == 3
        assert any("label:bounty" in q for q in queries)
        assert any("USD" in q for q in queries)


def test_logging(caplog):
    sentinel = "synthetic-private-value"
    def handler(request):
        assert request.headers["authorization"] == "Bearer " + sentinel
        if request.url.path == "/search/issues":
            return httpx.Response(200, json=dict(items=[issue(title="Python " + sentinel, comments=1)],
                                                  incomplete_results=False, total_count=1))
        return httpx.Response(200, json=[])

    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        gh = GitHub(httpx.MockTransport(handler), token=sentinel)
        asyncio.run(gh.search(Profile(skills=["python"])))
    assert sentinel not in caplog.text
    record, = [json.loads(r.getMessage().split(" ", 1)[1]) for r in caplog.records
               if r.getMessage().startswith("github_scan ")]
    assert record["token_configured"] and record["auth"] == "unverified"
    assert record["timeline"]["comment_mismatch"] == 1
    assert record["checks"] == gh.checks and record["quota"]["core"]["wait"] == 0


@pytest.mark.parametrize("text", [
    "Implement credit card tokenization", "Fix the credit balance counter",
    "This issue has not yet been assigned", "The task isn't reserved",
])
def test_more_technical(text):
    assert scan(fake(body="Reward $125\n" + text))["opportunities"]


@pytest.mark.parametrize("text", [
    "This ticket is assigned", "Not claimed, but assigned to @dev",
    "Implement credit card tokenization. Payment in store credit",
    "Fix the credit balance counter. Reward is in credits only",
    "Not only claimed, but assigned", "Reserved for core members",
])
def test_real_restrictions(text):
    assert not scan(fake(body="Reward $125\n" + text))["opportunities"]


@pytest.mark.parametrize("text", [
    "Use Python instead of JavaScript", "Implement Python rather than JavaScript",
    "Use Python not JavaScript", "Do not change JavaScript, but use Python",
    "JavaScript is not required, Python is required.",
])
def test_contrast(text):
    assert task_hits(text, ["python", "javascript"]) == ["python"]


def test_automation_with_evidence():
    source = fake(note(1, "Reward $125"), title="Dependency Dashboard", body="Python bounty $125",
                  author_association="NONE", user=dict(type="Bot", login="bot"))
    row, = scan(source)["opportunities"]
    assert row["reward_source"].endswith("#issuecomment-1")


def test_priority_with_bounds():
    source = Fake(items=[issue(1, title="Python", body="Bounty $5"),
                         issue(2, title="Python", body="Bounty $120")])
    row, = scan(source, Profile(skills=["python"], minimum_reward=20), checks=1)["opportunities"]
    assert row["reward"] == "120" and len(source.timelines) == 1


@pytest.mark.parametrize("status,auth", [(401, "rejected"), (403, "unverified"),
                                          (429, "unverified"), (200, "verified")])
def test_auth_log(status, auth, caplog):
    from backend.app.integrations.github.quota import Limited
    marker = "synthetic-unsafe"
    def reply(request):
        return httpx.Response(status, headers={"x-oauth-scopes": "public_repo", "x-private": marker},
                              json=dict(items=[], total_count=0, incomplete_results=False, message=marker))

    gh = GitHub(httpx.MockTransport(reply), token=marker)
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        if status == 200:
            asyncio.run(gh.search(Profile(skills=["python"])))
        else:
            with pytest.raises(httpx.HTTPStatusError if status == 401 else Limited):
                asyncio.run(gh.search(Profile(skills=["python"])))
    assert marker not in caplog.text
    log, = [json.loads(r.getMessage()[12:]) for r in caplog.records
            if r.getMessage().startswith("github_scan ")]
    assert log["auth"] == auth
    if status != 200:
        assert log["counters"][f"http_{status}"] > 0


def test_cached_diagnostics(caplog):
    gh = GitHub(httpx.MockTransport(fake()))
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        for _ in range(2):
            asyncio.run(gh.search(Profile(skills=["python"])))
    first, second = [json.loads(r.getMessage()[12:]) for r in caplog.records
                     if r.getMessage().startswith("github_scan ")]
    assert first["auth"] == "anonymous" and first["timeline"]["complete"] == 1
    assert second["counters"]["hits"] and not second["timeline"]
    assert not second["counters"].get("core_calls")


@pytest.mark.parametrize("failure", ["timeout", "invalid_response", "limited"])
def test_timeline_diagnostics(failure, caplog):
    upstream = fake()
    def reply(request):
        if request.url.path == "/search/issues":
            return upstream(request)
        if failure == "timeout":
            raise httpx.ReadTimeout("unsafe-detail")
        return httpx.Response(429 if failure == "limited" else 200, json={"body": "unsafe-detail"})

    from backend.app.integrations.github.quota import Limited
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        try:
            assert not scan(reply, checks=1)["opportunities"]
        except (httpx.ReadTimeout, ValueError, Limited):
            pass  # No completed review to return.
    assert "unsafe-detail" not in caplog.text
    log, = [json.loads(r.getMessage()[12:]) for r in caplog.records
            if r.getMessage().startswith("github_scan ")]
    assert log["timeline"][failure] == log["counters"]["checks_used"] == 1
