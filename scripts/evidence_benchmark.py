"""Offline combined-app evaluation. Each case gets a cold guard and isolated provider budget."""
import argparse
import asyncio
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
import logging
from math import ceil
import os
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

import httpx

from .evidence_cases import CASES, HOLDOUT
from . import context_cases


def setup(directory):
    for name in ("TAVILY_API_KEY", "BRAVE_SEARCH_API_KEY", "GITHUB_TOKEN"):
        os.environ.pop(name, None)
    os.environ.update(BOUNTYSENSE_HOSTS="localhost", BOUNTYSENSE_SEARCH_RPM="6",
                      BOUNTYSENSE_DB=str(Path(directory) / "temporary.sqlite3"))
    from backend.app.api import production
    production.check_storage(production.miner.provider.github.store)


class Capture(logging.Handler):
    def emit(self, record):
        if record.getMessage().startswith("miner_request "):
            self.trace = json.loads(record.getMessage().split(" ", 1)[1])


async def request(directory, number, question, results, failure=None, paper=None):
    from backend.app.api import miner, production
    from backend.app.integrations.github.storage import Store
    from backend.app.services import public_search, tavily
    calls = Counter()

    def upstream(req):
        calls[req.url.host] += 1
        if str(req.url) == tavily.URL:
            if failure == "timeout":
                raise httpx.ReadTimeout("fixture")
            if failure:
                return httpx.Response(failure)
            return httpx.Response(200, json={"results": results, "response_time": 0.26})
        if req.url.host == "api.crossref.org":
            return httpx.Response(200, json={"message": {"items": [paper] if paper else []}})
        if req.url.host == "api.gdeltproject.org":
            return httpx.Response(200, json={"articles": []})
        if req.url.host in ("en.wikipedia.org", "api.worldbank.org", "pypi.org"):
            return httpx.Response(404)
        raise AssertionError("Unexpected provider")

    transport = httpx.MockTransport(upstream)
    budget = tavily.Budget(Store(Path(directory) / f"case-{number}.db"))
    miner.public = public_search.PublicSearch(transport, tavily_client=tavily.Client("mock-only-key", budget, transport))
    miner.provider.github.transport = transport
    app = production.create_app()
    logger = logging.getLogger("uvicorn.error")
    capture = Capture()
    logger.setLevel(logging.INFO)
    logger.addHandler(capture)
    try:
        async with httpx.AsyncClient(base_url="http://localhost", transport=httpx.ASGITransport(app=app)) as c:
            start = perf_counter()
            response = await c.post("/miner/v1/search", json={"query": question})
            ms = round(1000 * (perf_counter() - start), 2)
    finally:
        logger.removeHandler(capture)
    assert calls["api.tavily.com"] <= 1
    return response, calls, ms, capture.trace


async def evaluate(directory, subset, details, extended=False):
    times, status, total, providers = [], Counter(), Counter(), Counter()
    cases = list(CASES)
    held = set(HOLDOUT)
    if extended:
        cases.extend(context_cases.MAIN)
        held.update(range(len(cases) + 1, len(cases) + 1 + len(context_cases.HOLDOUT)))
        cases.extend(context_cases.HOLDOUT)
    for i, case in enumerate(cases, 1):
        if (i in held) != (subset == "holdout"):
            continue
        results = []
        for n, (host, title, text, age) in enumerate(case.rows):
            when = datetime.now(timezone.utc) - timedelta(days=age) if age is not None else None
            results.append(dict(url=f"https://{host}/articles/{i}?view=full", title=title, content=text,
                                score=0.96 - 0.1*n, published_date=when.isoformat() if when else None))
        paper = None
        if case.paper:
            day = (datetime.now(timezone.utc) - timedelta(days=14)).date()
            paper = {"DOI": "10.1234/example.123", "title": [case.paper], "type": "journal-article",
                     "published": {"date-parts": [[day.year, day.month, day.day]]}}
        r, calls, ms, trace = await request(directory, i, case.query, results, case.failure, paper)
        providers.update(calls)
        status[r.status_code] += 1
        times.append(ms)
        data = r.json()
        total["answerable"] += bool(case.expected)
        if r.status_code == 200:
            valid = (set(data) == {"answer", "brief", "sources"} and data["answer"].strip()
                     and 0 < len(data["brief"].strip()) <= 80 and data["sources"])
            total["contract"] += int(bool(valid))
            allowed = {"https://doi.org/" + paper["DOI"]} if paper else {
                results[j]["url"] for j in case.citations}
            cited = bool(data["sources"]) and set(data["sources"]) <= allowed
            total["correct_sources"] += cited
            supported = (valid and cited and case.expected and all(
                marker.casefold() in data["answer"].casefold() for marker in case.expected))
            outcome = "supported" if supported else "incorrect"
        else:
            outcome = "unanswered" if case.expected else "rejected"
        total[outcome] += 1
        if details:
            print(i, r.status_code, outcome, data.get("brief", ""), trace.get("retrieval", {}))
    print(json.dumps(dict(subset=subset, n=len(times), counts=total, statuses=status, calls=providers,
                          median_ms=round(median(times), 2), p95_ms=sorted(times)[ceil(.95*len(times))-1])))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--subset", choices=("main", "holdout"), default="main")
    parser.add_argument("--details", action="store_true")
    parser.add_argument("--extended", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        setup(directory)
        asyncio.run(evaluate(directory, args.subset, args.details, args.extended))
