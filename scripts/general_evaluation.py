"""Anonymous production ASGI evaluation. No metered mode or remote target."""
import argparse
import asyncio
from collections import Counter
import json
from math import ceil
import os
from pathlib import Path
import random
from statistics import median
from tempfile import TemporaryDirectory
import time

import httpx

# Stable IDs. Keep the holdout out of development reports.
QUESTIONS = """What is the population of India according to the World Bank?
Where is the headquarters of Google?
Who wrote Pride and Prejudice?
What does SMTP stand for?
What causes a solar eclipse?
How does a transformer work?
Who is the current president of France?
What was the population of Mexico in 2021?
Where is the Taj Mahal located?
What is the latest GitHub release of cli/cli?
Find research papers on forest fires published between 2021 and 2023.
What's the capital of Mongolia?
How many natural satellites does Jupiter have?
How does a heat pump work?
Who was Katherine Johnson?
Which country hosted the 2016 Summer Olympics?
What is the latest stable version of beautifulsoup4 on PyPI?
Current weather in Reykjavík, Iceland
Explain continental drift
Who founded SpaceX?
What is the release date of Python 3.12?
What is the current price of copper in USD?
Describe the Python package tenacity
Find recent news about offshore wind power
Who won the 2019 Cricket World Cup?
How do REST and GraphQL differ?
What is the World Bank income group of Morocco?
Where is Spotify headquartered?
When was Marie Curie born?
How many earthquakes of magnitude 4.5 or higher were recorded worldwide in the last day?
Recent commits for python/cpython
What was the GDP per capita of Chile in 2020?
What is a neutron star?
What is the capital of Côte d'Ivoire?
Find the latest ECB reference rate of EUR to NOK
What does TLS stand for?
Where is Lake Baikal?
What are the latest USGS earthquakes worldwide?
How tall is Mount Kilimanjaro?
What are the main environmental issues caused by plastic waste?
Find beginner-friendly Ruby developer bounties
Who directed Spirited Away?
Find studies about ocean acidification
What is the current CEO of Nvidia called?
Why does ice float on water?
Which region is Thailand in?
Define plate tectonics
Find the latest release of prometheus/prometheus
How does Python's asyncio.gather work?
Where is the headquarters of the World Health Organization?
solar energy storage technology
What is the current PyPI version of pytest?
Who is the author of The Hobbit?
What is the unemployment rate in Canada this month?""".splitlines()
HOLDOUT = frozenset(random.Random(7843).sample(range(3, len(QUESTIONS) + 1), 12))


async def run(output, subset, directory):
    for name in ("TAVILY_API_KEY", "BRAVE_SEARCH_API_KEY", "GITHUB_TOKEN"):
        os.environ.pop(name, None)
    os.environ.update(BOUNTYSENSE_DB=str(Path(directory) / "evaluation.sqlite3"),
                      BOUNTYSENSE_HOSTS="localhost", BOUNTYSENSE_SEARCH_RPM="6")
    from backend.app.api import production
    production.check_storage(production.miner.provider.github.store)
    app = production.create_app()
    starts = []
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                 base_url="http://localhost") as client:
        with output.open("x", encoding="utf-8") as log:
            for i, question in enumerate(QUESTIONS, 1):
                if subset != "all" and (i in HOLDOUT) != (subset == "holdout"):
                    continue
                if len(starts) >= 6:
                    await asyncio.sleep(max(0, starts[-6] + 60.2 - time.monotonic()))
                starts.append(time.monotonic())
                response = await client.post("/miner/v1/search", json={"query": question})
                row = dict(id=i, holdout=i in HOLDOUT, query=question, status=response.status_code,
                           ms=round(1000 * (time.monotonic() - starts[-1])), data=response.json())
                print(json.dumps(row), file=log, flush=True)


def report(path, subset, verified, wrong, insufficient):
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    rows = [r for r in rows if subset == "all" or r["holdout"] == (subset == "holdout")]
    durations = sorted(r["ms"] for r in rows)
    ok = {r["id"] for r in rows if r["status"] == 200}
    empty = {r["id"] for r in rows if r["data"].get("brief", "").startswith(("No qualifying", "No GitHub"))}
    graded = verified | wrong | insufficient
    if (not rows or len(graded) != len(verified) + len(wrong) + len(insufficient)
            or not graded <= ok - empty):
        raise SystemExit("Invalid review IDs or empty selection")
    clarification = sum(r["status"] == 422 and r["data"].get("error", {}).get("message", "").startswith(
        ("Subject or requested fact unclear.", "Ambiguous subject.")) for r in rows)
    print(dict(n=len(rows), status=dict(Counter(r["status"] for r in rows)), http_success=len(ok)/len(rows),
               empty_reviews=len(empty), clarifications=clarification, insufficient=len(insufficient),
               verified=len(verified), supported_rate=len(verified)/len(rows), incorrect=len(wrong),
               ungraded=sorted(ok - graded - empty), median_ms=median(durations),
               p95_ms=durations[ceil(.95 * len(rows))-1], tavily_calls=0, estimated_credits=0))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New JSON lines file, or existing file to review")
    parser.add_argument("--subset", choices=["main", "holdout", "all"], default="main")
    parser.add_argument("--review", action="store_true")
    parser.add_argument("--verified", nargs="*", type=int, default=[])
    parser.add_argument("--wrong", nargs="*", type=int, default=[])
    parser.add_argument("--insufficient", nargs="*", type=int, default=[])
    args = parser.parse_args()
    if not args.review:
        with TemporaryDirectory() as directory:
            asyncio.run(run(args.output, args.subset, directory))
    report(args.output, args.subset, set(args.verified), set(args.wrong), set(args.insufficient))
