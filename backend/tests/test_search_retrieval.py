"""Production routing with controlled provider responses, no network or credentials."""
import asyncio
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
import logging
import re

import httpx
import pytest

from backend.app.api import miner
from backend.app.services import web
from backend.app.services.miner_query import Unsupported, parse
from backend.app.services.public_search import route
from backend.tests.test_miner import Fake, issue
from backend.tests.test_miner_delivery import app_for, ask, traces
from backend.tests.test_production import site
from scripts.production_challenge import REGRESSIONS


def organization(name="Microsoft", role="CEO", days=0, person="Rae Example"):
    content = ("{{Infobox company\n| products = {{list|A|B\n}}\n"
               "| key_people = {{ubl|[[" + person + "]] ([[" + role + "]])}}\n| revenue = 1\n}}")
    stamp = datetime.now(timezone.utc) - timedelta(days=days)
    rev = dict(revid=987, timestamp=stamp.isoformat(), slots={"main": {"content": content}})
    return {"query": {"pages": [dict(ns=0, title=name, revisions=[rev])]}}


def earthquakes(url, minutes=0):
    now = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    def event(key, age):
        props = dict(type="earthquake", mag=3.2, place="Near " + key,
                     time=int((now - timedelta(minutes=age)).timestamp() * 1000),
                     url="https://earthquake.usgs.gov/earthquakes/eventpage/" + key)
        return dict(id=key, properties=props)
    return dict(metadata=dict(status=200, count=2, generated=int(now.timestamp()*1000), url=url),
                features=[event("older", 5), event("newer", 1)])


def test_previous_five_actual_router(site, monkeypatch, caplog):
    now = datetime.now(timezone.utc).isoformat()
    upstream = Fake(items=[issue(title="Python task", created_at=now, updated_at=now)])
    monkeypatch.setattr(miner.provider.github, "transport", httpx.MockTransport(upstream))

    def read(request):
        assert "x-subscription-token" not in request.headers
        data = {
            "api.github.com": dict(tag_name="v7", draft=False, prerelease=False, published_at=now,
                                   html_url="https://github.com/pallets/flask/releases/tag/v7"),
            "pypi.org": dict(info=dict(name="fastapi", version="5.6", yanked=False)),
            "en.wikipedia.org": organization(),
            "earthquake.usgs.gov": earthquakes(str(request.url)),
        }
        return httpx.Response(200, json=data[request.url.host])

    app = app_for(monkeypatch, site, read)
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        results = ask(app, [{"query": q} for q in REGRESSIONS])
    assert [row["route"] for row in traces(caplog)] == [
        "current", "release", "quakes", "organization", "bounty"]
    assert all(row["upstream_attempted"] for row in traces(caplog))
    for response, value in zip(results, ["5.6", "v7", "Near newer", "Rae Example", "1 GitHub lead"]):
        assert response.status_code == 200
        data = response.json()
        assert data["sources"] and value in data["brief"] and value in data["answer"]
        assert re.fullmatch(r"[^!?\n]{1,79}\.", data["brief"]) and ". " not in data["brief"]
    assert upstream.queries and all("created:>=" in q and "language:python" in q for q in upstream.queries)


@pytest.mark.parametrize("args", [dict(name="Microsoft Labs"), dict(role="former CEO"),
                                  dict(role="CFO"), dict(days=31), dict(days=-1)])
def test_leadership_not_just_name_match(args, site, monkeypatch):
    app = app_for(monkeypatch, site, lambda req: httpx.Response(200, json=organization(**args)))
    result, = ask(app, [{"query": "Could you please tell me who is Microsoft's CEO?"}])
    assert result.status_code == 404


@pytest.mark.parametrize("edit", ["old", "wrong_feed", "future", "duplicate", "wrong_link"])
def test_quake_provenance(site, monkeypatch, edit):
    def read(request):
        data = earthquakes(str(request.url), minutes=16 if edit == "old" else 0)
        if edit == "wrong_feed":
            data["metadata"]["url"] = web.QUAKES["2.5"]
        if edit == "future":
            data["features"][0]["properties"]["time"] = data["metadata"]["generated"] + 1
        if edit == "duplicate":
            data["features"][1] = data["features"][0]
        if edit == "wrong_link":
            data["features"][1]["properties"]["url"] = "https://example.org"
        return httpx.Response(200, json=data)
    result, = ask(app_for(monkeypatch, site, read), [{"query": "Latest USGS earthquakes"}])
    assert result.status_code == 404


def test_unrounded_magnitudes(site, monkeypatch):
    def read(request):
        feed = earthquakes(str(request.url))
        feed["features"][0]["properties"]["mag"] = 2.45
        return httpx.Response(200, json=feed)
    result, = ask(app_for(monkeypatch, site, read), [
        {"query": "How many magnitude 2.5+ earthquakes were recorded worldwide in the last day?"}])
    assert "lists 1 magnitude 2.5" in result.json()["brief"]


def test_constraint_preservation():
    assert route("Find recent Python developer bounties").category == "bounty"
    assert parse("recent Python developer bounties") == parse("recent Python bounties")
    for query in ("Python developer bounties without tests", "Python or Go developer issues"):
        with pytest.raises(Unsupported):
            route(query)
    assert route("Latest earthquakes in Italy").category != "quakes"
    assert route("Please look up the latest release for Org/Lib!").topic == "org/lib"
    assert route("Who is the chief executive officer of North Wind?").topic == "north wind"


def test_year_bound_citations(site, monkeypatch):
    def read(request):
        assert request.url.params["filter"] == "from-pub-date:2021-01-01,until-pub-date:2023-12-31"
        items = [{"type": "journal-article", "title": ["Heat transfer"], "DOI": f"10.1234/{year}",
                  "published": {"date-parts": [[year, 10, 1]]}} for year in (2020, 2022, 2024)]
        items.append({**items[1], "DOI": "10.1234/abc.newsarticle"})
        return httpx.Response(200, json={"message": {"items": items}})
    result, = ask(app_for(monkeypatch, site, read), [
        {"query": "Find studies on heat transfer from 2021 to 2023"}])
    assert result.json()["sources"] == ["https://doi.org/10.1234/2022"]
    assert "2022-10-01" in result.json()["brief"]


@pytest.mark.parametrize("change", ["year", "country", "metric", "none"])
def test_indicator_binding(site, monkeypatch, change):
    def read(request):
        if request.url.path.endswith("/country"):
            rows = [dict(id="ABC", iso2Code="AB", region=dict(id="Z"), name="Example")]
        else:
            assert request.url.path.endswith("/ABC/indicator/SP.POP.TOTL")
            rows = [dict(countryiso3code="DEF" if change == "country" else "ABC",
                         indicator=dict(id="XYZ" if change == "metric" else "SP.POP.TOTL"),
                         date="2020" if change == "year" else "2021", value=23456)]
        return httpx.Response(200, json=[dict(pages=1), rows])
    result, = ask(app_for(monkeypatch, site, read), [{"query": "Population of Example in 2021"}])
    if change == "none":
        assert "23,456" in result.json()["brief"] and "2021" in result.json()["sources"][0]
    else:
        assert result.status_code == 404


def test_headline_dates_and_origin(site, monkeypatch):
    def read(request):
        assert request.url.host == "api.gdeltproject.org"
        now = datetime.now(timezone.utc)
        articles = [dict(title="Ocean research teams explore coastal waters", url=f"https://example.org/{i}",
                         seendate=(now - timedelta(days=i)).strftime("%Y%m%dT%H%M%SZ"))
                    for i in (20, 1)]
        return httpx.Response(200, json={"articles": articles})
    app = app_for(monkeypatch, site, read)
    good, origin = ask(app, [{"query": "Find recent news about ocean research"},
                             {"query": "Find recent news from a specific publisher"}])
    assert good.json()["sources"] == ["https://example.org/1"]
    assert origin.status_code == 422


def test_mixed_budget_timeout_retry_and_cache(site, monkeypatch):
    calls = []
    def read(request):
        calls.append(request.url.host)
        if request.url.host == "en.wikipedia.org":
            delay = datetime.now(timezone.utc) + timedelta(seconds=45)
            return httpx.Response(429, headers={"Retry-After": format_datetime(delay, usegmt=True)})
        if request.url.host == "earthquake.usgs.gov":
            raise httpx.ReadTimeout("timeout")
        return httpx.Response(200, json=dict(info=dict(name="rich", version="1.2", yanked=False)))
    app = app_for(monkeypatch, site, read)
    responses = ask(app, [{"query": q} for q in [
        "Define Helium", "Latest version of rich", "Latest USGS earthquakes", "Define Carbon",
        "Latest version of RICH", "Latest version of rich", "Latest version of rich"]])
    assert [r.status_code for r in responses] == [503, 200, 504, 503, 200, 200, 429]
    assert 35 <= int(responses[3].headers["retry-after"]) <= 45
    assert 1 <= int(responses[-1].headers["retry-after"]) <= 60
    assert calls == ["en.wikipedia.org", "pypi.org", "earthquake.usgs.gov"]


def test_shared_cache_fill(site, monkeypatch):
    calls = []
    async def read(request):
        calls.append(request)
        await asyncio.sleep(.06)
        return httpx.Response(200, json=dict(info=dict(name="testpkg", version="3", yanked=False)))
    app = app_for(monkeypatch, site, read)
    async def burst():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://localhost") as client:
            return await asyncio.gather(*(client.post(path, json={"query": "Latest version of testpkg"})
                                          for path in ["/api/miner/v1/search", "/miner/v1/search"] * 2))
    responses = asyncio.run(burst())
    assert sorted(r.status_code for r in responses) == [200, 200, 200, 429]
    assert len(calls) == 1


def test_bounded_fallback_no_key_forwarding(site, monkeypatch):
    calls = []
    def read(request):
        calls.append(request.url.host)
        if request.url.host == "api.search.brave.com":
            raise httpx.ConnectTimeout("timeout")
        assert "x-subscription-token" not in request.headers
        page = dict(ns=0, index=1, lastrevid=3, extract="Lea West designed Elm Tower in 1900.")
        return httpx.Response(200, json={"query": {"pages": [page]}})
    result, = ask(app_for(monkeypatch, site, read, "dummy-test"), [{"query": "Who designed Elm Tower?"}])
    assert calls == ["api.search.brave.com", "en.wikipedia.org"]
    assert "Lea West" in result.json()["brief"]
