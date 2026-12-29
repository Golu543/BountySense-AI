import asyncio
import re

import httpx
import pytest

from backend.app.api import miner
from backend.app.integrations.github.miner import Sample
from backend.app.services.public_search import Missing, PublicSearch, Unsupported, route
from backend.app.services.telegraph import render


def check(result):
    assert set(result.model_dump()) == {"answer", "sources", "brief"}
    assert len(result.brief) <= 80
    assert re.fullmatch(r"[^!?\n.]+\.", result.brief)


@pytest.mark.parametrize("partial,held", [(True, False), (False, False), (False, True)])
def test_coverage(partial, held):
    sample = Sample(partial=partial, pending=int(partial))
    if held:
        sample.matches.append(dict(held_for="claimed", url="https://github.com/a/b/issues/1"))
    reply = render(sample)
    check(reply)
    assert "No qualifying" in reply.brief
    if partial:
        assert "pending" in reply.answer and "retry" in reply.answer.lower()


def page(**changes):
    data = dict(pageid=42, ns=0, title="Violin", lastrevid=123,
                extract="A violin is a string instrument.", pageprops={})
    return {"query": {"pages": [{**data, **changes}]}}


def test_reference():
    calls = []
    def fetch(request):
        calls.append(request)
        return httpx.Response(200, json=page())
    provider = PublicSearch(httpx.MockTransport(fetch))
    plan = route("What is a violin?")
    answer = asyncio.run(provider.search(plan))
    check(answer)
    assert "string instrument" in answer.answer and "CC BY-SA" in answer.answer
    assert answer.sources == ["https://en.wikipedia.org/w/index.php?oldid=123"]
    assert asyncio.run(provider.search(plan)) == answer and len(calls) == 1
    assert calls[0].url.params["titles"] == "violin"


@pytest.mark.parametrize("changes", [{"pageprops": {"disambiguation": ""}}, {"ns": 1},
                                     {"missing": True}, {"extract": ""}, {"title": "Piano"}])
def test_ambiguous(changes):
    provider = PublicSearch(httpx.MockTransport(lambda r: httpx.Response(200, json=page(**changes))))
    with pytest.raises((Missing, Unsupported)):
        asyncio.run(provider.search(route("Define violin")))


@pytest.mark.parametrize("q", ["What is https://example.org", "Describe my account",
                               "Explain the current stock price", "What is a|b", "Define API key"])
def test_unsupported(q):
    with pytest.raises(Unsupported):
        route(q)


@pytest.mark.parametrize("q,topic", [("Explain C++", "C++"), ("Describe The Beatles", "The Beatles")])
def test_preserve_title(q, topic):
    assert route(q).topic == topic


@pytest.mark.parametrize("version", ["1.2.3", "bad. New sentence", "x! Click", "**evil**", "a" * 64])
def test_publisher_text_does_not_split_brief(version):
    data = {"info": {"name": "pip", "yanked": False, "version": version}}
    provider = PublicSearch(httpx.MockTransport(lambda r: httpx.Response(200, json=data)))
    reply = asyncio.run(provider.search(route("Latest PyPI version of pip")))
    assert len(reply.brief) <= 80
    assert re.fullmatch(r"PyPI lists pip version 1[.]2[.]3[.]|A matching public record was found[.]", reply.brief)


def test_burst(monkeypatch):
    calls = []

    async def fetch(request):
        calls.append(request)
        await asyncio.sleep(0.08)
        return httpx.Response(200, json=page())
    monkeypatch.setattr(miner, "public", PublicSearch(httpx.MockTransport(fetch)))
    async def burst():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=miner.app),
                                     base_url="http://localhost") as c:
            return await asyncio.gather(*(c.post("/miner/v1/search", json={"query": "Define violin"})
                                          for _ in range(4)))
    responses = asyncio.run(burst())
    assert sorted(r.status_code for r in responses) == [200, 200, 200, 429]
    assert len(calls) == 1


@pytest.mark.parametrize("status,payload,expected", [
    (302, {}, 502), (200, {"error": {"code": "maxlag"}}, 503),
    (200, page(lastrevid=-1), 502), (200, page(lastrevid="host"), 502),
    (429, {}, 503), (200, page(pageprops={"disambiguation": ""}), 422),
    (200, {}, 502), (200, page(missing=True), 404)])
def test_no_unverified_results(monkeypatch, status, payload, expected):
    calls = []
    def fetch(request):
        calls.append(request)
        return httpx.Response(status, json=payload, headers={"location": "http://localhost/"})
    instance = PublicSearch(httpx.MockTransport(fetch))
    monkeypatch.setattr(miner, "public", instance)
    result = asyncio.run(miner.run_search(miner.SearchRequest(query="Explain violin")))
    assert result.status_code == expected and len(calls) == 1 and not instance.cache
    assert b"localhost" not in result.body
    if expected == 503:
        assert asyncio.run(miner.run_search(miner.SearchRequest(query="Define violin"))).status_code == 503
        assert len(calls) == 1
