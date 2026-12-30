"""Offline controls for evidence boundaries and time-sensitive searches."""
import asyncio
from datetime import datetime, timezone
from unittest.mock import patch

import httpx
import pytest

from backend.app.services.public_search import Missing, PublicSearch, Unsupported, route, summarize


@pytest.mark.parametrize("question,title,wrong,right", [
    ("When was Grey Tower built?", "Grey Tower",
     "Grey Tower was built by a firm founded in 1850.", "Grey Tower was built in 1860."),
    ("When was Jo Ray born?", "Jo Ray",
     "Jo Ray (active 1920-1930) was a poet.", "Jo Ray (1901-1970) was a poet."),
    ("Where is River Park?", "River Park",
     "River Park is a park featured in National Geographic.", "River Park is a park in Canada."),
    ("How tall is West Tower?", "West Tower",
     "West Tower has a nearby mast 90 metres tall.", "West Tower is 90 metres tall."),
    ("How many moons does Xena have?", "Moons of Xena",
     "Two moons of another planet were discovered before the first moon of Xena.",
     "There are three known moons of Xena."),
])
def test_direct_evidence(question, title, wrong, right):
    plan = route(question)
    page = dict(ns=0, title=title, pageid=2, lastrevid=456, extract=wrong)
    data = {"query": {"pages": [page]}}
    with pytest.raises(Unsupported):
        summarize(plan, data)
    page["extract"] = right
    text, sources, _ = summarize(plan, data)
    assert right in text and sources == ["https://en.wikipedia.org/w/index.php?oldid=456"]


@pytest.mark.parametrize("new_day", [24, 29])
def test_rate_cache_clock_change(new_day):
    xml = (b'<Envelope xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref">'
           b'<Cube><Cube time="2026-12-25"><Cube currency="CAD" rate="1.5"/>'
           b'</Cube></Cube></Envelope>')
    provider = PublicSearch(httpx.MockTransport(lambda r: httpx.Response(200, content=xml)))
    plan = route("Exchange rate EUR to CAD")
    with patch("backend.app.services.rates.datetime", wraps=datetime) as clock:
        clock.now.return_value = datetime(2026, 12, 28, 23, 59, 59, tzinfo=timezone.utc)
        assert "1.5 CAD" in asyncio.run(provider.search(plan)).answer
        clock.now.return_value = datetime(2026, 12, new_day, tzinfo=timezone.utc)
        with pytest.raises(Missing):
            asyncio.run(provider.search(plan))


@pytest.mark.parametrize("body", [
    {"draft": True}, {"prerelease": True}, {"tag_name": "v2/../v1"},
    {"html_url": "https://example.org/releases/tag/v1"}, {"published_at": "2099-01-01T00:00:00Z"},
])
def test_repository_provenance(body):
    plan = route("Latest GitHub release of acme/sample")
    data = dict(draft=False, prerelease=False, tag_name="v1", published_at="2025-01-01T00:00:00Z",
                html_url="https://github.com/acme/sample/releases/tag/v1")
    def read():
        return asyncio.run(PublicSearch(httpx.MockTransport(lambda r: httpx.Response(200, json=data))).search(plan))
    assert read().sources == [data["html_url"]]
    data.update(body)
    with pytest.raises(Missing):
        read()


def test_publication():
    day = datetime.now(timezone.utc).date()
    plan = route(f"Find papers on public health since {day.year}")
    record = dict(title=["Public health"], DOI="10.1234/abcd", type="journal-article")
    data = {"message": {"items": [record]}}
    for parts in ([day.year], [day.year-1, 12, 31], [day.year+1, 1, 1]):
        record["published"] = {"date-parts": [parts]}
        with pytest.raises(Missing):
            summarize(plan, data)
    record["published"] = {"date-parts": [[day.year, day.month, day.day]]}
    assert str(day) in summarize(plan, data)[0]


def test_issue_time():
    from backend.app.integrations.github.miner import created_in_window, GitHub
    from backend.app.services.miner_query import parse
    filters = parse("Python bounties posted in the last 24 hours")
    now = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
    start = filters.since(now)
    assert all("created:>=" in q for q in GitHub().queries(filters))
    assert start.day == 4 and start.hour == 12
    assert created_in_window({"created_at": start.isoformat()}, start, now)
    for invalid in (None, "2026-12-04T11:59:59Z", "2099-01-01T00:00:00Z", "2026-12-05"):
        assert not created_in_window({"created_at": invalid}, start, now)


def test_stable():
    plan = route("Latest stable PyPI version of requests")
    info = {"name": "requests", "version": "3.0rc1", "yanked": False}
    with pytest.raises(Missing):
        summarize(plan, {"info": info})


def test_commit_window():
    from backend.app.services.recent import repository
    plan = route("Recent commits in acme/sample")
    row = dict(sha="a"*40, html_url="https://github.com/acme/sample/commit/" + "a"*40,
               commit={"committer": {"date": datetime.now(timezone.utc).isoformat()}})
    assert repository(plan, [row], Missing)[1] == [row["html_url"]]
    row["commit"]["committer"]["date"] = "2020-01-01T00:00:00Z"
    with pytest.raises(Missing):
        repository(plan, [row], Missing)
