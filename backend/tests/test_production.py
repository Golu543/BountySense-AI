"""Offline tests of the combined host. No local user data or upstream HTTP."""
import asyncio
import logging

import httpx
import pytest

from backend.app.api import miner, production
from backend.app.integrations.github.miner import GitHub
from backend.app.integrations.github.storage import Store
from backend.app.services.telegraph import BountyProvider
from backend.tests.test_miner import Fake, issue


@pytest.fixture
def site(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>dashboard</html>")
    (dist / "assets" / "test.js").write_text("void 0")
    (dist / "mark.svg").write_text("<svg/>")
    monkeypatch.setenv("BOUNTYSENSE_HOSTS", "localhost,127.0.0.1")
    monkeypatch.setenv("BOUNTYSENSE_DOCS", "0")
    monkeypatch.setenv("BOUNTYSENSE_SEARCH_RPM", "6")
    monkeypatch.setenv("BOUNTYSENSE_DB", str(tmp_path / "state.db"))
    fake = Fake(items=[issue(title="Python task")])
    gh = GitHub(httpx.MockTransport(fake), store=Store(tmp_path / "state.db"))
    monkeypatch.setattr(miner, "provider", BountyProvider(gh))
    return dist


def request(app, path, method="GET", **kwargs):
    async def send():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://localhost") as client:
            return await client.request(method, path, **kwargs)
    return asyncio.run(send())


@pytest.mark.parametrize("path", production.PAGES)
def test_dashboard_refresh(site, path):
    r = request(production.create_app(site), path)
    assert r.status_code == 200 and "dashboard" in r.text
    assert r.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("path", ["/api/unknown", "/v2/unknown", "/miner/v1/missing", "/api/discover",
                                  "/assets/missing.js", "/.env", "/api/diagnostics", "/diagnostics",
                                  "/openapi.json", "/docs", "/api/docs", "/api/openapi.json",
                                  "/redoc", "/assets/%2e%2e/index.html"])
def test_no_fallback(site, path, monkeypatch):
    monkeypatch.setenv("BOUNTYSENSE_DIAGNOSTICS", "1")
    r = request(production.create_app(site), path)
    assert r.status_code == 404 and r.json()["detail"]
    assert "no-store" in r.headers["cache-control"]


def test_asset_and_opt_in_documentation(site, monkeypatch):
    monkeypatch.setenv("BOUNTYSENSE_DOCS", "1")
    app = production.create_app(site)
    assert request(app, "/assets/test.js").text == "void 0"
    assert request(app, "/mark.svg").text == "<svg/>"
    assert request(app, "/docs").status_code == 200
    paths = request(app, "/openapi.json").json()["paths"]
    assert production.SEARCH.issubset(paths) and "/diagnostics" not in paths


@pytest.mark.parametrize("prefix", ["", "/api"])
def test_contracts(site, prefix):
    app = production.create_app(site)
    assert request(app, prefix + "/health").json()["status"] == "ok"
    assert request(app, prefix + "/ready").json()["status"] == "ready"
    assert request(app, prefix + "/v1/demo").json()["mode"] == "synthetic"
    for endpoint in ("/v1/search", "/v2/search"):
        r = request(app, prefix + endpoint, "POST", json={"invalid": "not-for-logs"})
        assert r.status_code == 422 and r.json()["detail"] and "not-for-logs" not in r.text
    answer = request(app, prefix + "/miner/v1/search", "POST", json={"query": "Python bounties"})
    assert set(answer.json()) == {"answer", "brief", "sources"} and len(answer.json()["brief"]) <= 80
    result = request(app, prefix + "/v3/opportunities", "POST", json={"skills": ["python"]}).json()
    assert result["opportunities"][0]["payment"] == "unverified"
    assert result["coverage"]["verified"] == 1


def test_body_and_media_type(site):
    app = production.create_app(site)

    async def chunks():
        yield b"a" * production.BODY_LIMIT
        yield b"b"

    for content in (b"x" * (production.BODY_LIMIT + 1), chunks()):
        r = request(app, "/api/v3/opportunities", "POST", content=content,
                    headers={"Content-Type": "application/json"})
        assert r.status_code == 413 and "x-request-id" in r.headers
    assert request(app, "/v1/search", "POST", content="{}").status_code == 415
    r = request(app, "/v3/opportunities", "POST", content="{", headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_profile"


@pytest.mark.parametrize("prefix", ["", "/api"])
def test_miner_utf8(site, prefix, monkeypatch):
    async def public_lookup(plan):
        return miner.SearchAnswer(answer="Caf\u00e9", brief="Caf\u00e9.", sources=[])
    monkeypatch.setattr(miner.public, "search", public_lookup)
    response = request(production.create_app(site), prefix + "/miner/v1/search", "POST",
                       json={"query": "Define coffee"})
    assert response.headers.get_list("content-type") == ["application/json; charset=utf-8"]
    assert "Caf\u00e9".encode("utf-8") in response.content


def test_shared_limit_and_reset(site, monkeypatch):
    monkeypatch.setenv("BOUNTYSENSE_SEARCH_RPM", "2")
    clock = [100]
    monkeypatch.setattr(production, "monotonic", lambda: clock[0])
    app = production.create_app(site)
    for path in ("/api/v3/opportunities", "/miner/v1/search"):
        assert request(app, path, "POST", json={}).status_code == 422
    limited = request(app, "/api/v1/search", "POST", json={},
                      headers={"X-Forwarded-For": "192.0.2.1"})
    assert limited.status_code == 429 and limited.headers["retry-after"] == "60"
    assert request(app, "/health").status_code == 200
    clock[0] += 60
    assert request(app, "/miner/v1/search", "POST", json={}).status_code == 422


@pytest.mark.parametrize("interval,total,accepted", [(1, 120, 12), (12, 10, 10)])
def test_miner_sustained_capacity(site, monkeypatch, interval, total, accepted):
    from backend.app.services.public_search import PublicSearch

    calls = []

    def upstream(request):
        calls.append(request)
        return httpx.Response(200, json={"info": {"name": "pip", "version": "25.1", "yanked": False}})

    monkeypatch.setattr(miner, "public", PublicSearch(httpx.MockTransport(upstream)))
    monkeypatch.delenv("BOUNTYSENSE_SEARCH_RPM", raising=False)
    monkeypatch.setattr(production, "monotonic", lambda: now)
    now = 0
    app = production.create_app(site)
    successes = 0
    for now in range(0, total * interval, interval):
        result = request(app, "/miner/v1/search", "POST", json={"query": "Latest PyPI version of pip"})
        if result.status_code == 429:
            assert result.headers["retry-after"] == str(60 - now % 60)
        else:
            assert result.status_code == 200
            successes += 1
    assert successes == accepted
    assert len(calls) == 1  # Only the guard clock advances. Cache hits consume budget too.


def test_hosts_and_origins(site):
    app = production.create_app(site)
    assert request(app, "/", headers={"Host": "unexpected.invalid"}).status_code == 400
    assert request(app, "/health", headers={"Host": "127.0.0.1:8000"}).status_code == 200
    assert "access-control-allow-origin" not in request(
        app, "/ready", headers={"Origin": "https://example.invalid"}).headers
    r = request(app, "/v1/search", "POST", json={}, headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403


@pytest.mark.parametrize("name,value", [("BOUNTYSENSE_HOSTS", "*"), ("BOUNTYSENSE_HOSTS", ""),
                                        ("BOUNTYSENSE_SEARCH_RPM", "0"), ("BOUNTYSENSE_SEARCH_RPM", "-1")])
def test_invalid_configuration(site, monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError):
        production.create_app(site)


def test_failure_redaction(site, caplog):
    app = production.create_app(site)

    @app.get("/failure")
    async def fail():
        raise ValueError("private-failure-marker")

    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        result = request(app, "/failure?query=private-query-marker")
    assert result.status_code == 500 and result.json()["error"]["code"] == "internal_error"
    assert "private-" not in result.text + caplog.text
    assert result.headers["x-request-id"] in caplog.text


def test_launcher_settings(site, monkeypatch):
    for name in ("httpx", "httpcore", "urllib3"):
        monkeypatch.setattr(logging.getLogger(name), "level", logging.WARNING)
    recorded = {}
    monkeypatch.setenv("PORT", "8091")
    monkeypatch.setattr(production, "create_app", lambda: object())
    monkeypatch.setattr(production.uvicorn, "run", lambda app, **kwargs: recorded.update(kwargs))
    production.main()
    assert recorded["workers"] == 1 and recorded["port"] == 8091
    assert not recorded["proxy_headers"] and not recorded["access_log"]
    assert 1 < recorded["limit_concurrency"] <= 32
