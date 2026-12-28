import pytest
import requests
import asyncio
import httpx
from backend.app.api import main


def request(method, path, **kwargs):
    async def call():
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test.local"
        ) as client:
            return await client.request(method, path, **kwargs)

    return asyncio.run(call())


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError("Unexpected network request")

    monkeypatch.setattr(requests.Session, "get", deny)


def test_health():
    assert request("GET", "/health").json()["status"] == "ok"


def test_demo():
    data = request("GET", "/v1/demo").json()
    assert data["mode"] == "synthetic"
    assert [r["priority"] for r in data["ranked"]] == [95, 85]


@pytest.mark.parametrize(
    "bad",
    [
        {"minimum": 501},
        {"pages": 0},
        {"mode": "url"},
        {"language": "python repo:test"},
        {"limit": 11},
        {"skills": []},
        {"token": "secret"},
    ],
)
def test_invalid(bad):
    assert request("POST", "/v1/search", json=bad).status_code == 422


@pytest.mark.parametrize(
    "exc,status",
    [
        (main.verify.ApiError("GitHub HTTP 403"), 503),
        (requests.Timeout(), 504),
        (ValueError("private"), 502),
    ],
)
def test_fail(monkeypatch, exc, status):
    def fail(*args):
        raise exc

    monkeypatch.setattr(main.verify, "search", fail)
    r = request("POST", "/v1/search", json={})
    assert r.status_code == status and "private" not in r.text


def test_lock():
    with main.slot:
        assert request("POST", "/v1/search", json={}).status_code == 429


def test_empty(monkeypatch):
    monkeypatch.setattr(main.verify, "search", lambda *args: ([], []))
    r = request("POST", "/v1/search", json={}).json()
    assert not r["partial"] and r["ranked_count"] == 0


@pytest.mark.parametrize("error", [False, True])
def test_pipeline(monkeypatch, error):
    issue = dict(
        id=10,
        title="Python fix",
        body="Bounty: $100",
        state="open",
        comments=0,
        html_url="https://github.com/demo/core/issues/10",
        user={"login": "dev", "type": "User"},
        author_association="OWNER",
    )

    def read(session, url, **params):
        if url == main.verify.API:
            return {"items": [issue]}, False
        assert url.endswith("/timeline")
        if error:
            raise main.verify.ApiError("GitHub HTTP 429")
        return [], False

    monkeypatch.setattr(main.verify, "read", read)
    result = request("POST", "/v1/search", json={}).json()
    assert result["partial"] == error and result["ranked_count"] == int(not error)
    assert len(result["preview"]["brief"]) <= 80
    assert result["preview"]["sources"] == ([] if error else [issue["html_url"]])
    if not error:
        assert result["ranked"][0]["payment"] == "unverified"
