import asyncio
import re

import httpx
import pytest

from backend.app.api import miner
from backend.app.services.public_search import PublicSearch, Unsupported, route


def ask(monkeypatch, query, record):
    def upstream(request):
        return httpx.Response(200, json=record)
    monkeypatch.setattr(miner, "public", PublicSearch(httpx.MockTransport(upstream)))

    async def call():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=miner.app),
                                     base_url="http://localhost") as client:
            return await client.post("/miner/v1/search", json={"query": query})
    response = asyncio.run(call())
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"brief", "answer", "sources"}
    assert len(body["brief"]) <= 80 and re.fullmatch(r"[^!?\n]+[.]", body["brief"])
    assert not re.search(r"\.\s", body["brief"])
    return response


@pytest.mark.parametrize("query,name", [
    ("What is the latest version of pydantic?", "pydantic"),
    ("What's the latest stable version of my-lib?", "my-lib"),
    ("Latest version of sample.tools", "sample.tools"),
    ("What is the current version of Python package sample_lib?", "sample_lib"),
])
def test_package(monkeypatch, query, name):
    data = {"info": {"name": name, "version": "3.10.2", "yanked": False}}
    body = ask(monkeypatch, query, data).json()
    assert "3.10.2" in body["brief"] and name in body["brief"]
    assert body["sources"] == [f"https://pypi.org/project/{name}/"]


@pytest.mark.parametrize("query", ["Latest version of https://example.org", "Latest version of my password",
                                  "Latest version of one or two", "Latest version of ../test"])
def test_no_arbitrary_package(query):
    with pytest.raises(Unsupported):
        route(query)


@pytest.mark.parametrize("question,title,excerpt,expected", [
    ("How many moons does Mars have?", "Moons of Mars",
     "The two moons of Mars are Phobos and Deimos.", "Mars has two moons, Phobos and Deimos."),
    ("How many moons does Xena have?", "Moons of Xena",
     "There are 15 known moons of Xena as of 2025.", "Xena has 15 known moons."),
    ("Where is Machu Picchu?", "Machu Picchu",
     "Machu Picchu is an Inca citadel located in the Eastern Cordillera of southern Peru on a ridge.",
     "Machu Picchu is in southern Peru."),
    ("Where is River Park?", "River Park", "River Park is a park in Canada.", "River Park is in Canada."),
    ("When was Grey Tower built?", "Grey Tower", "Grey Tower was built in 1860.", "Grey Tower was built in 1860."),
])
def test_wiki(monkeypatch, question, title, excerpt, expected):
    page = dict(ns=0, title=title, lastrevid=5, pageid=1, extract=excerpt + " Caf\u00e9 \u2014 Per\u00fa.")
    response = ask(monkeypatch, question, {"query": {"pages": [page]}})
    assert response.json()["brief"] == expected
    assert response.headers.get_list("content-type") == ["application/json; charset=utf-8"]
    assert "Caf\u00e9 \u2014 Per\u00fa" in response.content.decode("utf-8")


def test_release(monkeypatch):
    data = dict(draft=False, prerelease=False, tag_name="v3.2.1", published_at="2025-02-12T00:00:00Z",
                html_url="https://github.com/acme/lib/releases/tag/v3.2.1")
    result = ask(monkeypatch, "Latest release of acme/lib", data).json()
    assert "v3.2.1" in result["brief"] and "acme/lib" in result["brief"]
