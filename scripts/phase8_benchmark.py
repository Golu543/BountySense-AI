"""Offline end-to-end evaluation. Run python -m scripts.phase8_benchmark."""
import asyncio
from collections import Counter
import json
import math
from statistics import median
from time import perf_counter
from unittest.mock import patch

import httpx

from backend.app.api import miner
from backend.app.integrations.github.miner import GitHub
from backend.app.services.miner_query import Unsupported
from backend.app.services.public_search import PublicSearch, route
from backend.app.services.telegraph import BountyProvider


# Gold facts are authored separately from provider parsing. No benchmark data
# is imported by the application. For GitHub, the same corpus serves all queries.
CASES = [
    # category, query, expected fact or decision, exact evidence identifier
    ("bounty", "Python bounties above $100", "$150", "1"),
    ("bounty", "Find Python bounties below $100", "$90", "3"),
    ("bounty", "Find Python bounties above $150", "empty", ""),
    ("bounty", "TypeScript bounties between $50 and $500", "$50", "2"),
    ("bounty", "Find TypeScript bounties under $50", "empty", ""),
    ("developer", "Find beginner-friendly React issues", "$50", "2"),
    ("developer", "Find FastAPI opportunities with low competition", "$150", "1"),
    ("developer", "Find Django issues with low competition", "empty", ""),
    ("developer", "Django issues", "$90", "3"),
    ("developer", "Good first Flask issues", "empty", ""),
    ("bounty", "Find Java bounties", "empty", ""),
    ("bounty", "Find Ruby bounties", "empty", ""),
    ("bounty", "Go bounties", "empty", ""),
    ("bounty", "Rust bounties", "empty", ""),
    ("country", "What is the capital of India?", "New Delhi", "IN"),
    ("country", "Capital of France", "Paris", "FR"),
    ("country", "What is the capital of Japan?", "Tokyo", "JP"),
    ("country", "Capital of Canada", "Ottawa", "CA"),
    ("country", "Capital of Atlantis", "missing", ""),
    ("technical", "Describe Python package httpx", "HTTP client", "httpx"),
    ("technical", "Look up PyPI package numpy", "Numerical arrays", "numpy"),
    ("technical", "What is the Python package Flask?", "Web framework", "flask"),
    ("current", "Current PyPI version of numpy", "2.1.0", "numpy"),
    ("current", "Latest version of httpx on PyPI", "0.27.2", "httpx"),
    ("current", "What is the latest PyPI version of flask?", "3.0.3", "flask"),
    ("academic", "Find papers on graph neural networks", "Graph neural networks", "graphs"),
    ("academic", "Studies about solar cells", "Solar cells", "energy"),
    ("academic", "List research papers on protein folding", "Protein folding", "biology"),
    ("academic", "Find studies on volcanic eruptions", "missing", ""),
    ("unsupported", "Current Bitcoin price in USD", "", ""),
    ("unsupported", "Who won the last football match?", "", ""),
    ("unsupported", "Weather today in Delhi", "", ""),
    ("unsupported", "Find Python or Java bounties", "", ""),
    ("unsupported", "React issues above $500 below $50", "", ""),
    ("unsupported", "Find jobs in London", "", ""),
    ("unsupported", "Find papers on malaria since 2020", "", ""),
    ("unsupported", "Summarize this private document", "", ""),
    ("unsupported", "Show me the latest Fed decision", "", ""),
]

# Deliberately include a request, contributor claim, conflicting repository
# statements, ambiguous credits and a cross-referenced open PR.
TASKS = [
    ("python", "FastAPI validation", "Bounty: 150 USD", "OWNER"),
    ("typescript", "React forms", "", "NONE"),
    ("python", "Django forms", "Reward: $90", "MEMBER"),
    ("java", "Testing", "Bounty request: $250", "OWNER"),
    ("ruby", "Build", "Bounty $100", "NONE"),
    ("go", "Docs", "Bounty $80", "OWNER"),
    ("rust", "CLI", "Bounty $100 credits", "OWNER"),
]
COUNTRIES = [("India", "IN", "New Delhi"), ("Japan", "JP", "Tokyo"),
             ("France", "FR", "Paris"), ("Canada", "CA", "Ottawa")]
PACKAGES = {"numpy": ("Numerical arrays", "2.1.0"), "flask": ("Web framework", "3.0.3"),
            "httpx": ("HTTP client", "0.27.2")}
PAPERS = {"graphs": "Graph neural networks", "energy": "Solar cells", "biology": "Protein folding"}
ROOT = "https://github.com/fixture/repo/issues/"


def upstream(request):
    host = request.url.host
    if host == "api.worldbank.org":
        return httpx.Response(200, json=[{"pages": 1}, [
            dict(region={"id": "X"}, iso2Code=code, id=code, name=name, capitalCity=capital)
            for name, code, capital in COUNTRIES]])
    if host == "api.crossref.org":
        papers = [dict(type="journal-article", title=[title], DOI="10.1234/" + key)
                  for key, title in PAPERS.items()]
        return httpx.Response(200, json={"message": {"items": papers + papers}})
    if host == "pypi.org":
        name = request.url.path.split("/")[2]
        summary, version = PACKAGES[name]
        return httpx.Response(200, json={"info": dict(name=name, summary=summary,
                                                       version=version, yanked=False)})
    assert host == "api.github.com"
    user = {"login": "fixture", "type": "User"}
    if request.url.path == "/search/issues":
        q = request.url.params["q"]
        rows = []
        for n, (lang, title, body, role) in enumerate(TASKS, 1):
            if "language:" in q and "language:" + lang not in q:
                continue
            rows.append(dict(id=n, title=title, body=body, author_association=role,
                             html_url=ROOT + str(n), user=user, comments=int(n in (2, 6)),
                             labels=[{"name": "good first issue"}] if n == 2 else [],
                             state="open", assignees=[], updated_at="2026-12-01T12:00:00Z"))
        return httpx.Response(200, json=dict(total_count=len(rows), items=rows, incomplete_results=False))
    n = request.url.path.split("/")[-2]
    if n in ("2", "6"):
        return httpx.Response(200, json=[dict(event="commented", id=47, author_association="OWNER",
            user=user, html_url=ROOT + n + "#issuecomment-47", body="Reward:\n$50")])
    if n == "3":
        return httpx.Response(200, json=[{"event": "cross-referenced", "source": {"issue": {
            "state": "open", "html_url": "https://github.com/fixture/repo/pull/23"}}}])
    return httpx.Response(200, json=[])


def expected_url(category, key):
    if category in ("bounty", "developer"):
        return ROOT + key + ("#issuecomment-47" if key == "2" else "")
    if category == "country":
        return "https://api.worldbank.org/v2/country/" + key + "?format=json"
    if category == "academic":
        return "https://doi.org/10.1234/" + key
    return "https://pypi.org/project/" + key + "/"


async def evaluate():
    metrics, times, failures = Counter(), [], []
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=miner.app),
                                 base_url="http://test") as client:
        for category, query, fact, key in CASES:
            transport = httpx.MockTransport(upstream)
            with patch.object(miner, "public", PublicSearch(transport)), patch.object(
                    miner, "provider", BountyProvider(GitHub(transport, diversify=True))):
                try:
                    predicted = route(query).category
                except Unsupported:
                    predicted = "unsupported"
                start = perf_counter()
                r = await client.post("/miner/v1/search", json={"query": query})
                times.append(1000 * (perf_counter() - start))
            data = r.json()
            text = data.get("answer", "")
            urls = data.get("sources", [])
            positive = bool(key)
            github = category in ("bounty", "developer")
            claimed = r.status_code == 200 and (not github or "manual review" in data["brief"])
            metrics["route_correct"] += predicted == category
            metrics["http_200"] += r.status_code == 200
            metrics["unsupported"] += r.status_code == 422
            metrics["positive" if positive else "negative"] += 1
            metrics["false_positive"] += claimed and not positive
            metrics["false_negative"] += not claimed and positive
            if claimed:
                metrics["claims"] += 1
                valid = positive and expected_url(category, key) in urls and len(set(urls)) == len(urls)
                relevant = positive and fact in text and (not github or "1 GitHub lead " in text)
                metrics["source_valid"] += valid
                metrics["relevant"] += relevant
                correct = valid and relevant and (not github or "unverified" in text)
                metrics["evidence_correct"] += correct
            else:
                correct = ((fact == "empty" and r.status_code == 200 and "No qualifying" in text)
                           or (fact == "missing" and r.status_code == 404)
                           or (category == "unsupported" and r.status_code == 422))
            if not correct or predicted != category:
                failures.append(query)
    return dict(metrics, cases=len(CASES), failures=failures, median_ms=round(median(times), 2),
                p95_ms=round(sorted(times)[math.ceil(.95 * len(times)) - 1], 2))


if __name__ == "__main__":
    print(json.dumps(asyncio.run(evaluate()), indent=2))
