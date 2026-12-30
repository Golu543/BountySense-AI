"""Synthetic ASGI integration tests. All GitHub traffic uses MockTransport."""
import asyncio
import time
from dataclasses import dataclass, field
from decimal import Decimal

import httpx
import pytest
from pydantic import ValidationError

from backend.app.api import miner
from backend.app.integrations.github.miner import GitHub, CHECKS
from backend.app.services.miner_query import parse, Unsupported
from backend.app.services.telegraph import BountyProvider, SearchAnswer

URL = "/miner/v1/search"
PY = "Find Python bounties above $100."
REACT = "Find beginner-friendly React issues."
FAST = "Find FastAPI opportunities with low competition."
TS = "Find TypeScript bounties between $50 and $500."


def issue(n=1, **overrides):
    return dict(dict(id=n, title="Fix parser", html_url=f"https://github.com/acme/lib{n}/issues/{n}",
                     body="Bounty $150", author_association="OWNER", user={"login": "dev", "type": "User"},
                     comments=0, labels=[], assignees=[], state="open",
                     updated_at="2026-12-27T00:00:00Z"), **overrides)


def comment(row, body):
    return dict(event="commented", id=42, body=body, author_association="MEMBER",
                user=row["user"], html_url=row["html_url"] + "#issuecomment-42")


@dataclass
class Fake:
    items: list = field(default_factory=list)
    events: list = field(default_factory=list)
    queries: list = field(default_factory=list)
    timelines: list = field(default_factory=list)
    pages: list = field(default_factory=list)
    bad: object = None
    more: bool = False

    def __call__(self, request):
        assert request.url.host == "api.github.com" and request.method == "GET"
        assert "authorization" not in request.headers
        if request.url.path == "/search/issues":
            self.queries.append(request.url.params["q"])
            if self.bad is not None:
                if isinstance(self.bad, Exception):
                    raise self.bad
                return self.bad
            return httpx.Response(200, json=dict(items=self.items, total_count=len(self.items),
                                                  incomplete_results=False))
        assert request.url.path.endswith("/timeline")
        self.timelines.append(request.url.path)
        self.pages.append(request.url.params["page"])
        headers = {"link": '<https://api.github.com/next>; rel="next"'} if self.more else {}
        return httpx.Response(200, json=self.events, headers=headers)


@pytest.fixture
def fake(monkeypatch):
    upstream = Fake()
    github = GitHub(httpx.MockTransport(upstream))
    monkeypatch.setattr(miner, "provider", BountyProvider(github))
    return upstream


def call(query=PY, path=URL, **kwargs):
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=miner.app),
                                     base_url="http://local") as client:
            if path != URL:
                return await client.get(path)
            return await client.post(path, **(kwargs or {"json": {"query": query}}))
    return asyncio.run(run())


def test_parse_examples():
    assert parse(PY).minimum == Decimal("100.01")
    assert parse(PY).language == "python"
    assert parse(REACT).skill == "react" and parse(REACT).beginner
    assert parse(FAST).low_competition and parse(FAST).skill == "fastapi"
    assert (parse(TS).language, parse(TS).minimum, parse(TS).maximum) == ("typescript", 50, 500)


def test_official_brief_limit():
    SearchAnswer(answer="sample", sources=[], brief="a" * 80)
    with pytest.raises(ValidationError):
        SearchAnswer(answer="sample", sources=[], brief="a" * 81)


@pytest.mark.parametrize("query", [
    "What is the current price of Bitcoin?", "Latest news on the Fed's rate decision?",
    "Python bounties between $500 and $5", "React issues above $10 below $80",
    "Python or Java bounties", "Python issues repo:other/foo", "Rust bounties $50",
    "Python bounties above $10.999", "Python bounties under $0", "issues", "   ",
])
def test_unsupported(fake, query):
    with pytest.raises(Unsupported):
        parse(query)
    result = call(query)
    assert result.status_code == 422 and result.json()["error"]["code"] == "unsupported_query"
    assert not fake.queries


@pytest.mark.parametrize("body", [
    {}, {"query": []}, {"query": 123}, {"query": "x" * 401}, {"query": ""},
    {"query": PY, "secret": "private"}, {"params": {"query": PY}}, {"query": "a\nb"},
])
def test_invalid(fake, body):
    response = call(json=body)
    assert response.status_code == 422 and "private" not in response.text
    assert not fake.queries


def test_malformed_json(fake):
    assert call(content=b"{", headers={"content-type": "application/json"}).status_code == 422


@pytest.mark.parametrize("query,amount,found", [
    (PY, 100, False), (PY, 100.01, True), (TS, 50, True), (TS, 500, True), (TS, 501, False),
])
def test_contract_and_bounds(fake, query, amount, found):
    row = issue(body="", comments=1)
    fake.items = [row]
    fake.events = [comment(row, f"Bounty ${amount}")]
    response = call(query)
    assert response.status_code == 200
    data = response.json()
    assert set(data) == {"answer", "brief", "sources"}
    assert len(data["brief"]) <= 80 and data["brief"].endswith(".")
    assert ("manual review" in data["brief"]) == found
    if found:
        assert data["sources"] == [row["html_url"], fake.events[0]["html_url"]]
        assert "MEMBER" in data["answer"] and "unverified" in data["answer"]
    else:
        assert "outside range" in data["answer"]
    assert len(fake.timelines) == 1 and len(set(fake.queries)) == 2
    assert all("language:" + parse(query).language in q for q in fake.queries)


def test_beginner_and_skill(fake):
    labels = [{"name": "good first issue"}]
    fake.items = [issue(title="React bug", labels=labels), issue(2, title="React bug"),
                  issue(3, title="Reactive bug", labels=labels)]
    data = call(REACT).json()
    assert "1 GitHub lead " in data["brief"]
    assert "skill missing" in data["answer"] and "beginner label missing" in data["answer"]
    assert any('label:"good first issue"' in q for q in fake.queries)


def test_competition_rescored_from_cache(fake):
    row = issue(title="FastAPI router", comments=1)
    fake.items = [row]
    fake.events = [comment(row, "/claim")]
    assert "competition seen" in call(FAST).json()["answer"]
    assert "manual review" in call("FastAPI bounties").json()["brief"]
    assert len(fake.timelines) == 1


@pytest.mark.parametrize("body,reason", [
    ("Bounty $300", "unclear or conflicting"), ("No payment", "negative signal"),
])
def test_conflicting_evidence(fake, body, reason):
    row = issue(comments=1)
    fake.items = [row]
    fake.events = [comment(row, body)]
    result = call().json()
    assert result["brief"].startswith("No qualifying") and reason in result["answer"]


def test_mirrors_and_advertised_only(fake):
    fake.items = [issue(body="Original issue: https://github.com/test/test/issues/7"),
                  issue(2, html_url="https://github.com/example/bounty-board/issues/1"),
                  issue(3, title="Bounty $200", body="", author_association="NONE")]
    data = call().json()
    assert "possible repost (2)" in data["answer"] and len(fake.timelines) == 1
    assert "unverified mentions: $200" in data["answer"]
    assert data["brief"].startswith("No qualifying")


def test_empty(fake):
    response = call()
    assert response.status_code == 404
    data = response.json()
    assert data["error"]["code"] == "no_evidence"
    assert data["sources"] == [] and "0 unique issues" in data["answer"]


def test_repository_language_does_not_override_task(fake):
    fake.items = [issue(title="[$50 BOUNTY] [Python] Fix", body="Bounty $50 (LT)"),
                  issue(2, labels=[{"name": "Python"}]), issue(3, body="Bounty $50 (LT)")]
    data = call(TS).json()
    assert "task language mismatch (2)" in data["answer"]
    assert "ambiguous reward unit" in data["answer"]
    assert not fake.timelines and data["brief"].startswith("No qualifying")


def test_incomplete(fake):
    fake.items, fake.more = [issue()], True
    data = call().json()
    assert "partial" in data["answer"] and data["brief"].startswith("No qualifying")
    fake.more = False
    assert "manual review" in call().json()["brief"]
    assert fake.pages == ["1", "2"]


def test_two_page_cap_and_late_withdrawal(fake):
    row = issue(comments=1)
    fake.items, fake.more = [row], True
    call()
    fake.events = [comment(row, "Bounty withdrawn")]
    call()
    assert "partial" in call().json()["answer"]
    assert fake.pages == ["1", "2"]


def test_malformed_timeline_never_qualifies(fake):
    fake.items, fake.events = [issue()], [{"event": "commented"}]
    assert call().status_code == 502
    fake.events = []
    assert "manual review" in call().json()["brief"]


def test_deadline_releases_gate(fake, monkeypatch):
    async def slow(query):
        await asyncio.sleep(1)
    monkeypatch.setattr(miner.provider, "search", slow)
    monkeypatch.setattr(miner, "DEADLINE", 0.01)
    assert call().status_code == 504
    assert miner.advanced.base.slot.acquire(blocking=False)
    miner.advanced.base.slot.release()


def test_primary_rate_reset(fake):
    fake.bad = httpx.Response(403, headers={"x-ratelimit-remaining": "0",
                                             "x-ratelimit-reset": str(int(time.time()) + 180)})
    result = call()
    assert result.status_code == 503 and int(result.headers["retry-after"]) >= 179


def test_open_pr_filters_low_competition(fake):
    fake.items = [issue(title="FastAPI fix")]
    fake.events = [{"event": "cross-referenced", "source": {"issue": {
        "html_url": "https://github.com/acme/lib1/pull/99", "state": "open"}}}]
    assert "competition seen" in call(FAST).json()["answer"]
    assert "Observed open PRs: 1" in call("FastAPI bounties").json()["answer"]


def test_incremental_and_expiry(fake, monkeypatch):
    fake.items = [issue(n) for n in range(1, CHECKS + 3)]
    first = call().json()
    assert "2 pending" in first["answer"] and "partial" in first["answer"]
    assert len(fake.timelines) == CHECKS
    second = call().json()
    assert "0 pending" in second["answer"] and "Oldest data" in second["answer"]
    assert len(set(fake.timelines)) == len(fake.timelines) == CHECKS + 2
    assert len(fake.queries) == 2
    monkeypatch.setattr("backend.app.integrations.github.miner.TTL", 0)
    call()
    assert len(fake.queries) == 4 and len(fake.timelines) == CHECKS * 2 + 2


@pytest.mark.parametrize("bad,status", [
    (httpx.ReadTimeout("private"), 504), (httpx.Response(500), 502),
    (httpx.Response(200, content=b"bad"), 502), (httpx.Response(200, json={}), 502),
    (httpx.ConnectError("private"), 502),
])
def test_upstream_failure(fake, bad, status):
    fake.bad = bad
    response = call()
    assert response.status_code == status and "private" not in response.text
    fake.bad = None
    fake.items = [issue()]
    recovered = call()
    assert recovered.status_code == 200
    assert fake.items[0]["html_url"] in recovered.json()["sources"]


def test_rate_limit_and_readiness(fake):
    fake.bad = httpx.Response(429, headers={"retry-after": "90"})
    result = call()
    assert result.status_code == 503 and int(result.headers["retry-after"]) >= 89
    assert call().status_code == 503 and call(path="/ready").status_code == 503
    assert len(fake.queries) == 1


def test_existing_routes_and_busy(fake):
    assert call(path="/health").status_code == call(path="/ready").status_code == 200
    assert call(path="/v1/demo").json()["ranked_count"] == 2
    assert {"/v1/search", "/v2/search", URL} <= call(path="/openapi.json").json()["paths"].keys()
    with miner.advanced.base.slot:
        assert call().status_code == 429
    assert not fake.queries
