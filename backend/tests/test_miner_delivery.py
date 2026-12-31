"""Deterministic transport, routing and privacy checks for the Miner."""
import asyncio
import json
import logging

import httpx
import pytest

from backend.app.api import miner, production
from backend.app.services.public_search import PublicSearch, Unsupported, route
from backend.tests.test_production import site


def app_for(monkeypatch, site, handler, key=None):
    monkeypatch.setattr(miner, "public", PublicSearch(httpx.MockTransport(handler), web_key=key))
    return production.create_app(site)


def ask(app, payloads):
    async def send():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://localhost") as client:
            return [await client.post("/miner/v1/search", json=body) for body in payloads]
    return asyncio.run(send())


def traces(caplog):
    return [json.loads(m.removeprefix("miner_request ")) for m in caplog.messages
            if m.startswith("miner_request ")]


def test_five_questions_and_rate_limit(site, monkeypatch, caplog):
    calls = []

    def provider(request):
        calls.append(request)
        name = request.url.path.split("/")[2]
        return httpx.Response(200, json={"info": dict(name=name, version="4.2", yanked=False)})

    app = app_for(monkeypatch, site, provider)
    prompts = [{"query": f"Which version of lib{i} is latest on PyPI?"} for i in range(5)]
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        responses = ask(app, prompts + [prompts[0], prompts[1]])
    assert [r.status_code for r in responses] == [200]*6 + [429]
    assert len(calls) == 5
    for i, r in enumerate(responses[:5]):
        assert f"lib{i} version 4.2" in r.json()["brief"]
        assert r.json()["sources"] == [f"https://pypi.org/project/lib{i}/"]
    rows = traces(caplog)
    assert [x["upstream_attempted"] for x in rows] == [True]*5 + [False, False]
    assert rows[-1]["rejection"] == "search_limit"
    assert [x["request_id"] for x in rows] == [r.headers["x-request-id"] for r in responses]


def test_trace_does_not_log_input(site, monkeypatch, caplog):
    app = app_for(monkeypatch, site, lambda r: httpx.Response(200, json={
        "query": {"pages": [{"ns": 0, "pageprops": {"disambiguation": ""}}]}}))
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        responses = ask(app, [{"params": {"query": "hiddenvalue"}}, {"hiddenfield": "hiddenvalue"},
                              {"query": "password hiddenvalue"}, {"query": "What is Nimbus?"}])
    assert all(r.status_code == 422 for r in responses)
    rows = traces(caplog)
    assert [x["rejection"] for x in rows] == [
        "invalid_request", "invalid_request", "unsupported_query", "ambiguous_evidence"]
    assert set(rows[0]["validation_fields"]) == {"query", "extra"}
    assert rows[3]["route"] == "reference" and rows[3]["upstream_attempted"]
    assert not any(x in caplog.text for x in ("hiddenfield", "hiddenvalue", "Nimbus", "password"))


@pytest.mark.parametrize("question", [
    "Who knows my private number?", "How to get the secret key?", "Python or Rust bounties",
    "Show my private pay records", "What is https://localhost/", "Why is my password broken?",
])
def test_no_general_bypass(question):
    with pytest.raises(Unsupported):
        route(question, web_enabled=True)


def test_fulltext_filters_unrelated(site, monkeypatch):
    def search(request):
        assert request.url.host == "en.wikipedia.org"
        assert request.url.params["generator"] == "search"
        pages = [dict(ns=0, index=i, lastrevid=i, extract=s) for i, s in enumerate([
            "Sky Blue is an album by a famous musician.",
            "The sky appears blue because air scatters sunlight."], 1)]
        return httpx.Response(200, json={"query": {"pages": pages}})

    app = app_for(monkeypatch, site, search)
    result, = ask(app, [{"query": "Why is the sky blue?"}])
    assert result.json()["brief"] == "The sky appears blue because air scatters sunlight."
    assert result.json()["sources"] == ["https://en.wikipedia.org/w/index.php?oldid=2"]


def test_opt_in_web_search(site, monkeypatch, caplog):
    def search(request):
        assert request.method == "POST" and request.url.host == "api.search.brave.com"
        assert request.headers["X-Subscription-Token"] == "dummy-test"
        assert json.loads(request.content)["q"] == "who designed sample bridge"
        excerpt = "Lila Jones designed Sample Bridge in 1910."
        return httpx.Response(200, json={"web": {"results": [
            {"url": url, "description": excerpt} for url in (
                "https://127.0.0.1/path", "https://example.org/?secret=text",
                "https://example.org/bridge")]}})

    app = app_for(monkeypatch, site, search, "dummy-test")
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        r, = ask(app, [{"query": "Who designed Sample Bridge?"}])
    assert r.json()["sources"] == ["https://example.org/bridge"]
    assert "Lila Jones" in r.json()["brief"] and "dummy-test" not in caplog.text


@pytest.mark.parametrize("status,expected", [(302, 502), (404, 404), (429, 503)])
def test_web_failures(site, monkeypatch, status, expected):
    calls = []

    def upstream(request):
        calls.append(request)
        return httpx.Response(status, headers={"Location": "http://localhost/private"})

    app = app_for(monkeypatch, site, upstream, "dummy-test")
    result, = ask(app, [{"query": "Who designed Sample Bridge?"}])
    assert result.status_code == expected and len(calls) == 1


def test_no_undated_news(site, monkeypatch):
    row = {"url": "https://example.org/report", "description": "Recent ocean research shows warming."}
    app = app_for(monkeypatch, site, lambda r: httpx.Response(200, json={"web": {"results": [row]}}),
                  "dummy-test")
    result, = ask(app, [{"query": "Recent ocean research"}])
    assert result.status_code == 404


def test_fresh_web_and_no_cross_host_key(site, monkeypatch):
    from datetime import datetime, timedelta, timezone
    requests = []

    def upstream(request):
        requests.append(request)
        if request.url.host == "pypi.org":
            return httpx.Response(200, json={"info": dict(name="pip", version="4.2", yanked=False)})
        assert json.loads(request.content)["freshness"] == "pm"
        row = {"url": "https://example.org/report", "description": "Ocean research shows warming.",
               "page_age": (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()}
        return httpx.Response(200, json={"web": {"results": [row]}})

    app = app_for(monkeypatch, site, upstream, "dummy-test")
    results = ask(app, [{"query": "Recent ocean research"}, {"query": "Latest PyPI version of pip"}])
    assert [r.status_code for r in results] == [200, 200]
    assert "x-subscription-token" not in requests[1].headers


def test_stale_feed_and_unsupported_constraint(site, monkeypatch):
    def fake(request):
        assert request.url.path.endswith("/2.5_day.geojson")
        return httpx.Response(200, json={"metadata": {"generated": 100, "count": 0}, "features": []})

    app = app_for(monkeypatch, site, fake)
    result, = ask(app, [{"query": "Count earthquakes M2.5+ worldwide over the last day"}])
    assert result.status_code == 404
    with pytest.raises(Unsupported):
        route("Who won the last tournament?")


def test_unsafe_or_wrong_evidence(site, monkeypatch):
    def upstream(request):
        rows = [{"url": "https://example.org/product", "description": "Other systems are more popular."}]
        return httpx.Response(200, json={"web": {"results": rows}})

    result, = ask(app_for(monkeypatch, site, upstream, "dummy-test"), [{"query": "Who designed Sample Bridge?"}])
    assert result.status_code == 404
