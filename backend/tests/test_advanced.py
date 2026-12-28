import asyncio
import httpx
import pytest
from backend.app.api import advanced as api


def call(path="/v2/search", **body):
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app),
                                     base_url="http://test.local") as client:
            if path == "/v2/search":
                return await client.post(path, json=body)
            return await client.get(path)
    return asyncio.run(run())


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError("Unexpected network call")
    monkeypatch.setattr(api.requests.Session, "get", deny)


def issue(n, body="", title="Python test", role="OWNER"):
    return dict(id=n, title=title, body=body, state="open", comments=0,
                html_url=f"https://github.com/org/repo{n}/issues/{n}",
                user={"type": "User", "login": "dev"}, author_association=role)


def test_routes():
    assert call("/health").json()["version"] == "0.5.0"
    assert call("/v1/demo").json()["ranked_count"] == 2
    assert len(call("/openapi.json").json()["paths"]) == 4


@pytest.mark.parametrize("settings", [
    {"languages": ["Python", "python"]}, {"languages": []},
    {"languages": ["Python repo:bad"]}, {"languages": ["Go", "Rust", "C"], "pages": 2},
    {"limit": 16}, {"minimum": 1001}, {"token": "private"}
])
def test_bounds(settings):
    assert call(**settings).status_code == 422


def test_live_shape_with_fixtures(monkeypatch):
    data = [issue(1, "Bounty $100"), issue(2), issue(3, "Bounty $50", role="NONE"),
            issue(4, "Bounty $50\nReward $100"), issue(5, "Bounty $30", "Fix $50")]
    def read(session, url, **params):
        if url.endswith("/timeline"):
            return [], False
        return {"items": data}, False
    monkeypatch.setattr(api.verify, "read", read)
    r = call().json()
    assert r["scanned"] == 5 and r["duplicate_hits"] == 15
    assert r["ranked_count"] == 1 and r["ranked"][0]["payment"] == "unverified"
    assert not r["partial"]
    assert {row["detail"] for row in r["held"]} == {
        "no_qualifying_amount_detected", "mention_without_qualifying_repo_offer",
        "multiple_repo_amounts", "title_amount_mismatch"}
    r = call(limit=2).json()
    assert r["unchecked"] == 3 and r["partial"] and r["complete_checks"] == 2


def test_rate_limit(monkeypatch):
    def denied(*args, **kwargs):
        raise api.verify.ApiError("GitHub HTTP 429")
    monkeypatch.setattr(api.verify, "read", denied)
    assert call().status_code == 503
    assert call().status_code == 503


def test_interleaving(monkeypatch):
    def search(session, lang, pages, title):
        start = (10 if title else 0) + (20 if lang == "TypeScript" else 0)
        return [issue(start+1), issue(start+2)], ["incomplete"]
    monkeypatch.setattr(api.verify, "search", search)
    monkeypatch.setattr(api.verify, "read", lambda *args, **kw: ([], False))
    r = call(limit=4).json()
    assert [x["url"].split("/")[-1] for x in r["held"]] == ["1","11","21","31"]
    assert len(r["warnings"]) == 4
