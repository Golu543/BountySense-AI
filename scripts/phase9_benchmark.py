"""New fixed reference set. Offline by default. --live uses six public requests."""
import argparse
import asyncio
from collections import Counter
from datetime import datetime, timezone
import json
from math import ceil
from pathlib import Path
import re
from statistics import median
import tempfile
from time import perf_counter
from unittest.mock import patch

import httpx

from backend.app.api import miner
from backend.app.integrations.github.miner import GitHub
from backend.app.integrations.github.storage import Store
from backend.app.services.public_search import PublicSearch
from backend.app.services.telegraph import BountyProvider

# Hand-labeled tasks. 1, 2 and 5 eligible. 3 conflicting, 4 restricted,
# 6 incomplete, 7 claimed, 8 withdrawn, 9 non-cash, 10 conditional.
TASKS = [
    ("rust", "CLI color support", "Bounty: 125 USD"),
    ("javascript", "Vue component", "Layout bug"),
    ("ruby", "Fix date parsing", "Reward $300"),
    ("go", "Dashboard", "Bounty $900 internal only"),
    ("python", "Flask migration", "Reward:\n$75"),
    ("php", "Renderer", "Bounty $95"),
    ("java", "Logging", "Bounty $220"),
    ("typescript", "CSS preview", "Bounty $250\nOffer withdrawn"),
    ("javascript", "Node.js CI", "Bounty $70 credits"),
    ("rust", "Runtime support", "Reward $190 pending funding"),
]
ROOT = "https://github.com/demo/task"
# Query -> expected fact and exact citation. No inference from production code.
CASES = [
    ("List open-source Rust bounties", "task1#1", ROOT + "1/issues/1"),
    ("Rust issues above $125", "", ""),
    ("Rust bounties at most $125", "task1#1", ROOT + "1/issues/1"),
    ("Beginner friendly Vue issues", "task2#2", ROOT + "2/issues/2#issuecomment-42"),
    ("Find JavaScript opportunities with low competition", "", ""),
    ("JavaScript bounties over $90", "task2#2", ROOT + "2/issues/2#issuecomment-42"),
    ("Ruby bounties over $100", "", ""),
    ("Find open Go issues", "", ""),
    ("PHP bounties above $75", "", ""),
    ("Java issues under $300", "", ""),
    ("TypeScript issues above $200", "", ""),
    ("Flask opportunities under $80", "task5#5", ROOT + "5/issues/5"),
    ("Python bounties between $75 and $75", "task5#5", ROOT + "5/issues/5"),
    ("Node.js opportunities above $60", "", ""),
    ("Find easy Python issues", "", ""),
    ("Python opportunities with low competition", "task5#5", ROOT + "5/issues/5"),
    ("What is the capital of Kenya?", "Nairobi", "KE"),
    ("Capital of Norway", "Oslo", "NO"),
    ("What is the capital of Portugal?", "Lisbon", "PT"),
    ("Capital of Peru", "Lima", "PE"),
    ("Capital of Neverland", "missing", ""),
    ("Describe Python package requests", "HTTP", "requests"),
    ("Current PyPI version of pytest", "8.3.4", "pytest"),
    ("Latest version of ruff on PyPI", "0.9.0", "ruff"),
    ("Look up Python package pandas", "data", "pandas"),
    ("Papers about quantum optics", "Quantum optics", "optics"),
    ("Find studies on urban transport", "Urban transport", "planning"),
    ("List papers on wind turbines", "Wind turbines", "wind"),
    ("Papers on medieval astronomy", "missing", ""),
    ("Find Rust and Go bounties", "unsupported", ""),
    ("Web design gigs paid in euros", "unsupported", ""),
    ("Current exchange rate USD to JPY", "unsupported", ""),
    ("Show recent news from Brazil", "unsupported", ""),
    ("Go issues between $50 and $20", "unsupported", ""),
    ("Python bounties without any comments", "unsupported", ""),
    ("What is the weather in Mumbai?", "unsupported", ""),
]
LIVE = ["Capital of Norway", "Capital of Peru", "What is the capital of Kenya?",
        "What is the capital of Portugal?", "Describe Python package requests",
        "Look up Python package pandas"]


def mock(request):
    host = request.url.host
    if host == "api.worldbank.org":
        rows = [("NO", "Norway", "Oslo"), ("PE", "Peru", "Lima"),
                ("PT", "Portugal", "Lisbon"), ("KE", "Kenya", "Nairobi")]
        return httpx.Response(200, json=[{"pages": 1}, [
            dict(name=name, id=code, iso2Code=code, capitalCity=city, region={"id": "X"})
            for code, name, city in rows]])
    if host == "pypi.org":
        name = request.url.path.split("/")[2]
        version, summary = {"requests": ("2.32", "HTTP client"), "pytest": ("8.3.4", "Tests"),
                            "pandas": ("2.2", "data analysis"), "ruff": ("0.9.0", "Linter")}[name]
        return httpx.Response(200, json={"info": dict(name=name, version=version,
                                                       summary=summary, yanked=False)})
    if host == "api.crossref.org":
        records = [("optics", "Quantum optics"), ("planning", "Urban transport"),
                   ("wind", "Wind turbines")]
        return httpx.Response(200, json={"message": {"items": [
            dict(title=[t], DOI="10.5678/" + k, type="journal-article") for k, t in records]}})
    assert host == "api.github.com" and "authorization" not in request.headers
    user = dict(type="User", login="fixture")
    if request.url.path == "/search/issues":
        q = request.url.params["q"]
        rows = [dict(id=i, html_url=f"{ROOT}{i}/issues/{i}", title=title, body=body,
                     comments=int(i in (2, 3, 6)), state="open", author_association="MEMBER",
                     user=user, updated_at="2026-12-01T00:00:00Z",
                     labels=[{"name": "easy"}] if i == 2 else [],
                     assignees=[user] if i == 7 else [])
                for i, (lang, title, body) in enumerate(TASKS, 1)
                if "language:" not in q or "language:" + lang in q.split()]
        return httpx.Response(200, json=dict(items=rows, total_count=len(rows), incomplete_results=False))
    i = int(request.url.path.split("/")[-2])
    events = []
    if i in (2, 3):
        events.append(dict(event="commented", user=user, author_association="OWNER", id=42,
                           html_url=f"{ROOT}{i}/issues/{i}#issuecomment-42",
                           body="Reward $110" if i == 2 else "Reward $350"))
    if i == 2:
        events.append({"event": "cross-referenced", "source": {"issue": {
            "html_url": "https://github.com/demo/task2/pull/5", "state": "open"}}})
    return httpx.Response(200, json=events)


def citation(key):
    if key.startswith("https://"):
        return key
    if key.isupper():
        return f"https://api.worldbank.org/v2/country/{key}?format=json"
    if key in ("optics", "planning", "wind"):
        return "https://doi.org/10.5678/" + key
    return f"https://pypi.org/project/{key}/"


# Expected USD, repository role, and issue/comment references are labeled
# separately from the upstream payload. Never infer them from Miner output.
OFFERS = {"task1#1": ("125", "MEMBER"), "task2#2": ("110", "OWNER"),
          "task5#5": ("75", "MEMBER")}
COMMON = ("ambiguous reward unit (1), assigned review (1), expired or withdrawn (1), "
          "funding uncertain (1), restricted (1), skill missing ")
# Gold issue citations (a trailing c means comment 42) and exclusion summaries.
GITHUB_GOLD = [
    ("1 10", "funding uncertain (1)"),
    ("1 10", "funding uncertain (1), outside range (1)"),
    ("1 10", "funding uncertain (1)"),
    ("2 2c 9 1", COMMON + "(4)"),
    ("2 9", "ambiguous reward unit (1), competition seen (1)"),
    ("2 2c 9", "ambiguous reward unit (1)"),
    ("3", "unclear or conflicting (1)"),
    ("4", "restricted (1)"),
    ("6", "incomplete (1)"),
    ("7", "assigned review (1)"),
    ("8", "expired or withdrawn (1)"),
    ("5 9 1", COMMON + "(4)"),
    ("5", ""),
    ("9 1", COMMON + "(5)"),
    ("5", "beginner label missing (1)"),
    ("5", ""),
]


def check_github(index, data):
    refs, exclusions = GITHUB_GOLD[index]
    _, fact, source = CASES[index]
    urls = []
    for ref in refs.split():
        n = ref.rstrip("c")
        urls.append(f"{ROOT}{n}/issues/{n}" + ("#issuecomment-42" if ref.endswith("c") else ""))
    if data.get("sources") != urls:
        return False
    text = data.get("answer", "")
    reasons = re.findall(r"^Excluded: (.*)\.$", text, re.M)
    disclaimer = "Funding, eligibility and actual competition remain unverified."
    if (reasons != ([exclusions] if exclusions else []) or not text.endswith(disclaimer)
            or text.lower().count("eligib") != 1):
        return False
    if not fact:
        return " advertised " not in text and data["brief"].startswith("No qualifying")
    amount, role = OFFERS[fact]
    line = (f"demo/{fact} [1] advertised ${amount} ({role} [{urls.index(source)+1}]). "
            "Observed open PRs: ")
    return text.count(" advertised ") == 1 and any(s.startswith(line) for s in text.splitlines())


async def measure(live=False):
    times, ages, mismatches = [], [], []
    c = Counter()
    with tempfile.TemporaryDirectory() as folder:
        transport = httpx.MockTransport(mock)
        gh = GitHub(transport, diversify=True, store=Store(Path(folder) / "bench.sqlite"))
        public = PublicSearch(None if live else transport)
        with patch.object(miner, "provider", BountyProvider(gh)), patch.object(miner, "public", public):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=miner.app),
                                         base_url="http://test") as client:
                for index, (query, fact, key) in enumerate(CASES):
                    if live and query not in LIVE:
                        continue
                    if not live:
                        public.next_read.clear()
                    t = perf_counter()
                    r = await client.post("/miner/v1/search", json={"query": query})
                    times.append(1000 * (perf_counter() - t))
                    c[str(r.status_code)] += 1
                    data = r.json()
                    answer = data.get("answer", "")
                    stamp = re.search(r"(?:Oldest data|Retrieved) ([0-9T:+-]+)", answer)
                    if stamp:
                        age = datetime.now(timezone.utc) - datetime.fromisoformat(stamp[1])
                        ages.append(round(age.total_seconds(), 2))
                    predicted = r.status_code == 200 and not data["brief"].startswith("No qualifying")
                    c["expected"] += bool(key)
                    c["claims"] += predicted
                    github = index < len(GITHUB_GOLD)
                    valid = not github or (r.status_code == 200 and check_github(index, data))
                    cited = bool(key) and (citation(key) in data.get("sources", []) if github
                                           else data.get("sources") == [citation(key)])
                    c["cited"] += predicted and cited
                    correct = valid and predicted and cited and fact.casefold() in answer.casefold()
                    c["relevant"] += correct
                    expected_status = {"missing": 404, "unsupported": 422}.get(fact, 200)
                    if not (correct if key else valid and not predicted and r.status_code == expected_status):
                        mismatches.append(index + 1)
                    if live:
                        print("case", index + 1, "status", r.status_code, "matched", bool(correct))
                        if r.status_code in (429, 503):
                            break
    return dict(mode="live" if live else "mock", cases=len(times), counts=dict(c),
                median_ms=round(median(times), 2), p95_ms=round(sorted(times)[ceil(.95 * len(times))-1], 2),
                max_age_seconds=max(ages, default=None), github=dict(gh.stats), mismatches=mismatches)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="Only six public metadata lookups")
    print(json.dumps(asyncio.run(measure(parser.parse_args().live)), indent=2))
