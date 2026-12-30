"""Phase 8 regression suite. No outbound network calls."""
import asyncio
import json
from pathlib import Path
import time

import httpx
import pytest

from backend.app.api import miner
from backend.app.integrations.github.miner import GitHub
from backend.app.integrations.github import offers
from backend.app.services.miner_query import parse, Unsupported
from backend.app.services.public_search import PublicSearch, route, summarize
from scripts.phase8_benchmark import evaluate, upstream


@pytest.mark.parametrize("body,status", [
    ("Bounty request: $120", "request_or_example"),
    ("Reward: 120 USD", "manual_review"),
    ("Bounty:\n$120", "manual_review"),
    ("Bounty $120 for HTTP request handling", "manual_review"),
    ("Bounty $120\nThis is not paid", "check_negative_signal"),
])
def test_offer_language(body, status):
    row = dict(title="Parser work", body=body, html_url="https://github.com/org/lib/issues/3",
               state="open", comments=0, user={"type": "User", "login": "dev"},
               author_association="MEMBER")
    assert offers.audit(row, [], True, 1, 500)["status"] == status


def test_open_source_phrase():
    assert route("Find open-source Python bounties").category == "bounty"


def test_independent_corpus():
    metrics = asyncio.run(evaluate())
    assert metrics["cases"] >= 30
    assert not metrics["failures"]
    assert metrics["false_positive"] == metrics["false_negative"] == 0


def test_offline_yaml_contract_subset():
    # JSON flow syntax is a subset of YAML 1.2. No arbitrary YAML loading.
    path = Path(__file__).parents[2] / "config/telegraph-miner.draft.yaml"
    config = json.loads(path.read_text(encoding="utf-8"))
    assert set(config) == {"version", "kind", "slug", "name", "base_url", "protocol",
                           "description", "rate_limit_per_sec", "endpoints", "semantics",
                           "input_schema", "output_schema", "intent_mapping"}
    assert config["kind"] == "miner" and config["version"] == "1"
    assert config["slug"] == "bountysense-dev-research-g543" and config["base_url"] == "https://loving-magic-production.up.railway.app"
    endpoint, = config["endpoints"]
    assert set(endpoint) == {"path", "external_path", "method", "intents", "description", "params"}
    assert endpoint["method"] == "POST" and endpoint["path"] == "/search"
    assert endpoint["external_path"] == "/miner/v1/search"
    assert config["intent_mapping"] == {"WEB_SEARCH_GENERAL": {
        "endpoint": endpoint["path"],
        "input": {"query": {"from": "query"}},
        "output": {field: {"path": field} for field in ("answer", "sources", "brief")},
    }}
    spec = miner.app.openapi()
    assert "post" in spec["paths"][endpoint["external_path"]]
    schema = spec["components"]["schemas"]
    for key, model in (("input_schema", "SearchRequest"), ("output_schema", "SearchAnswer")):
        declared, actual = config[key], schema[model]
        assert declared["type"] == actual["type"] == "object"
        assert declared["additionalProperties"] is actual["additionalProperties"] is False
        assert set(declared["properties"]) == set(declared["required"]) == set(actual["required"])
        for name, field in declared["properties"].items():
            expected = actual["properties"][name]
            for constraint in ("type", "items", "minLength", "maxLength"):
                assert field.get(constraint) == expected.get(constraint)
    assert schema["SearchRequest"]["required"] == ["query"]
    assert set(schema["SearchAnswer"]["required"]) == {"answer", "sources", "brief"}
    assert schema["SearchAnswer"]["properties"]["brief"]["maxLength"] == 80
    param, = endpoint["params"]["body"]["required"]
    assert (param["type"], param["name"]) == ("string", "query")
    assert (config["semantics"]["supported_intents"] == endpoint["intents"]
            == param["intents"] == ["WEB_SEARCH_GENERAL"])


def test_cursor_isolated_and_deduped():
    pages = []
    def fake(request):
        r = upstream(request)
        if request.url.path != "/search/issues":
            return r
        page = int(request.url.params["page"])
        pages.append(page)
        data = r.json()
        data["total_count"] = 40
        if page == 1:
            data["items"] = data["items"][:1]
        return httpx.Response(200, json=data)

    gh = GitHub(httpx.MockTransport(fake), checks=1)
    first = parse("Python bounties")
    assert asyncio.run(gh.search(first)).page == 1
    assert asyncio.run(gh.search(parse("Python bounties above $100"))).page == 1
    second = asyncio.run(gh.search(first))
    assert second.page == 2 and second.scanned == 1 and second.partial
    assert pages == [1, 1, 2, 2]
    gh.cursors[first] = (2, time.time() - 130, set())
    assert asyncio.run(gh.search(first)).page == 1


def test_changed_issue_invalidates_overlapping_stream():
    updated = False
    def fake(request):
        r = upstream(request)
        if request.url.path != "/search/issues" or not updated:
            return r
        data = r.json()
        data["items"][0].update(updated_at="2026-12-05T00:00:00Z", body="Bounty withdrawn")
        return httpx.Response(200, json=data)

    gh = GitHub(httpx.MockTransport(fake))
    filters = parse("Python bounties above $100")
    assert asyncio.run(gh.search(filters)).matches
    updated = True
    assert not asyncio.run(gh.search(parse("FastAPI issues"))).matches
    assert not asyncio.run(gh.search(filters)).matches


@pytest.mark.parametrize("settings", [{"pages": 0}, {"checks": 11}, {"pages": 5}])
def test_invalid_budgets(settings):
    with pytest.raises(ValueError):
        GitHub(**settings)


def test_single_transient_retry():
    requests = []
    def fake(request):
        requests.append(request)
        return httpx.Response(503)
    gh = GitHub(httpx.MockTransport(fake))
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(gh.search(parse("Go bounties")))
    assert len(requests) == 2


@pytest.mark.parametrize("text", [
    "Find papers on github_pat_example", "Current PyPI version of sk-test",
    "Capital of password", "Find papers on secret key", "What is the current version of Linux?",
    "Find papers on cats without dogs", "Find bounties and papers on Python",
])
def test_unknown_or_private_requests(text):
    with pytest.raises(Unsupported):
        route(text)


def test_conflicting_doi():
    works = [dict(title=[title], type="journal-article", DOI="10.1234/abc")
             for title in ["Graph theory", "Modern graph theory"]]
    with pytest.raises(Unsupported):
        summarize(route("Papers on graph theory"), {"message": {"items": works}})


def test_public_cache_freshness():
    calls = []
    def fake(request):
        calls.append(request)
        return upstream(request)
    public = PublicSearch(httpx.MockTransport(fake))
    query = route("Capital of France")
    one = asyncio.run(public.search(query))
    assert asyncio.run(public.search(query)) == one and len(calls) == 1
    public.cache[query] = (0, one)
    public.next_read.clear()
    asyncio.run(public.search(query))
    assert len(calls) == 2


@pytest.mark.parametrize("status,expected", [(429, 503), (500, 502), (200, 502), (404, 404)])
def test_public_failure_no_fallback(monkeypatch, status, expected):
    calls = []
    def fake(request):
        calls.append(request)
        return httpx.Response(status, content=b"private")
    monkeypatch.setattr(miner, "public", PublicSearch(httpx.MockTransport(fake)))
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=miner.app),
                                     base_url="http://test") as client:
            result = await client.post("/miner/v1/search", json={"query": "Capital of India"})
            assert result.status_code == expected and "private" not in result.text
            if status == 429:
                assert "retry-after" in result.headers
                assert (await client.post("/miner/v1/search", json={"query": "Capital of Canada"})).status_code == 503
    asyncio.run(run())
    assert len(calls) == 1
