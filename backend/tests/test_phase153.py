"""Offline Phase 15.3 regressions. All responses are synthetic."""
import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re

import httpx
import pytest

from backend.app.api import miner
from backend.app.services.public_search import PublicSearch, route


def ask(monkeypatch, query, title, extract, description=""):
    def fetch(request):
        assert request.url.params["titles"].lower() == title.lower()
        page = dict(title=title, ns=0, lastrevid=77, pageid=1, extract=extract,
                    pageprops={"wikibase-shortdesc": description})
        return httpx.Response(200, json={"query": {"pages": [page]}})
    monkeypatch.setattr(miner, "public", PublicSearch(httpx.MockTransport(fetch)))
    return asyncio.run(miner.run_search(miner.SearchRequest(query=query)))


def test_intent_cache_key():
    assert route("Who is Jordan?") != route("Describe Jordan")


@pytest.mark.parametrize("query,title,text,description", [
    ("Who is Jordan?", "Jordan", "Jordan is a country in West Asia.", "Country in West Asia"),
    ("Who is Acme?", "Acme", "Acme is a company founded in 1901.", "American company"),
    ("Where is Taylor?", "Taylor", "Taylor was a poet born in Paris.", "French poet"),
    ("When was Castle X built?", "Castle X", "Castle X was destroyed in 1620.", "Castle in Spain"),
    ("When was Alex Grey born?", "Alex Grey", "Alex Grey was elected in 1977.", "Scientist"),
    ("How many moons does Xena have?", "Moons of Xena", "Two probes visited in 1993.", ""),
])
def test_wrong_evidence(monkeypatch, query, title, text, description):
    response = ask(monkeypatch, query, title, text, description)
    assert response.status_code in (404, 422)


@pytest.mark.parametrize("query,title,text,description", [
    ("Who was Jo Li?", "Jo Li", "Jo Li was a scientist.", "Chinese scientist"),
    ("Where is Castle X?", "Castle X", "Castle X is a castle located in Spain.", "Castle in Spain"),
    ("When was Castle X built?", "Castle X", "Castle X was constructed in 1720.", ""),
    ("When was Jo Li born?", "Jo Li", "Jo Li (born 2 June 1960) is a scientist.", "Scientist"),
    ("When did the Battle of Hills take place?", "Battle of Hills",
     "The Battle of Hills took place in 1234.", ""),
    ("How many moons does Xena have?", "Moons of Xena", "Xena has three moons.", ""),
    ("How high is Mount Beta?", "Mount Beta", "Mount Beta is 2,450 metres high.", ""),
    ("Where is Acme headquartered?", "Acme", "Acme is a company headquartered in Kyiv.", "Company"),
])
def test_supported(monkeypatch, query, title, text, description):
    reply = ask(monkeypatch, query, title, text, description)
    assert text in reply.answer and "CC BY-SA" in reply.answer
    assert reply.sources == ["https://en.wikipedia.org/w/index.php?oldid=77"]


def test_draft():
    data = json.loads(Path("config/telegraph-miner.draft.yaml").read_text())
    assert re.fullmatch(r"bountysense-[a-z0-9-]+", data["slug"])
    cap = data["rate_limit_per_sec"]
    assert type(cap) is int and cap == 1
    assert "six searches per minute" in data["endpoints"][0]["description"]


@pytest.mark.parametrize("days", [0, 5, -1])
def test_rates(monkeypatch, days):
    stamp = (datetime.now(timezone.utc).date() - timedelta(days=days)).isoformat()
    def fetch(request):
        assert request.url.host == "www.ecb.europa.eu"
        xml = (f'<Envelope xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref">'
               f'<Cube><Cube time="{stamp}"><Cube currency="USD" rate="1.25"/>'
               '</Cube></Cube></Envelope>')
        return httpx.Response(200, content=xml)
    monkeypatch.setattr(miner, "public", PublicSearch(httpx.MockTransport(fetch)))
    query = miner.SearchRequest(query="What is the exchange rate of USD to EUR?")
    reply = asyncio.run(miner.run_search(query))
    if days:
        assert reply.status_code == 404
    else:
        assert "0.8 EUR" in reply.answer and stamp in reply.answer


@pytest.mark.parametrize("intent,kind,text", [
    ("location", "place", "The city of Example is famous for cheese."),
    ("built", "place", "The building was built by an engineer born in 1860."),
    ("event", "concept", "The battle was commemorated in 2010."),
    ("birth", "person", "A painter was active 1930-1950."),
    ("moons", "concept", "Three moons were once thought to exist but none were confirmed."),
    ("height", "place", "The tower is a 30 metres long structure with a high ceiling."),
    ("end", "concept", "A historian (1900-1970) wrote about the conflict."),
    ("founded", "organization", "It was not founded in 2010."),
])
def test_relationship(intent, kind, text):
    from backend.app.services import facts
    assert not facts.supported(intent, kind, text)


def test_calendar_and_cache(monkeypatch):
    text = "Alex Example (4 May 1700 [O.S. 23 April 1700] - 2 June 1777) was a painter."
    reply = ask(monkeypatch, "When was Alex Example born?", "Alex Example", text, "Painter")
    assert text in reply.answer
    assert route("When was Alex Example born?") != route("When did Alex Example die?")


def test_production_guard(monkeypatch):
    from backend.app.api.production import Guard
    calls = []

    async def fake(request):
        calls.append(request)
        await asyncio.sleep(0.08)
        return httpx.Response(200, json={"info": {"name": "pip", "version": "25.1", "yanked": False}})
    monkeypatch.setattr(miner, "public", PublicSearch(httpx.MockTransport(fake)))

    async def trial():
        guarded = Guard(miner.app, ["localhost"], 6)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=guarded),
                                     base_url="http://localhost") as client:
            async def call():
                result = await client.post("/miner/v1/search", json={"query": "Latest PyPI version of pip"})
                return result.status_code
            assert sorted(await asyncio.gather(*(call() for _ in range(4)))) == [200, 200, 200, 429]
            assert [await call() for _ in range(3)] == [200, 200, 429]
    asyncio.run(trial())
    assert len(calls) == 1


@pytest.mark.parametrize("text", ["Current exchange rate GBP to CHF", "Latest exchange rate of CAD to EUR",
                                  "What is the live exchange rate from USD to JPY?"])
def test_no_spot_quote(text):
    from backend.app.services.public_search import Unsupported
    with pytest.raises(Unsupported):
        route(text)
