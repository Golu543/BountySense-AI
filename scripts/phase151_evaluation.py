"""Frozen Phase 15.1 checks. Default is offline routing only."""
import argparse
import asyncio
from collections import Counter
import re
import statistics
import time
from urllib.parse import urlsplit

import httpx

from backend.app.services.public_search import route, Unsupported

# Expected concepts are evaluation criteria only, never supplied to retrieval.
CASES = [
    ("What is osmosis?", "membrane"),
    ("Explain photosynthesis", "light"),
    ("What is DNA?", "genetic"),
    ("What is insulin?", "hormone"),
    ("Define mitosis", "cell"),
    ("What is gravity?", "mass"),
    ("What is a photon?", "electromagnetic"),
    ("Explain entropy", "thermodynamic|disorder"),
    ("What is helium?", "element"),
    ("What is sodium chloride?", "salt"),
    ("What is a volcano?", "lava|magma"),
    ("What is basalt?", "rock"),
    ("Describe the Pacific Ocean", "oceanic|largest"),
    ("What is the Sahara?", "desert"),
    ("What is Mount Everest?", "mountain"),
    ("Who was Ada Lovelace?", "mathematician"),
    ("Who was Alan Turing?", "mathematician|computer scientist"),
    ("Who was Marie Curie?", "physicist"),
    ("Who was Nelson Mandela?", "South Africa"),
    ("Who was Jane Austen?", "novelist"),
    ("What is a compiler?", "programming language"),
    ("Describe Linux", "operating system"),
    ("What is PostgreSQL?", "database"),
    ("Explain TCP", "protocol"),
    ("What is a telescope?", "instrument|observe"),
    ("What is inflation?", "price"),
    ("Define democracy", "government|power"),
    ("What is jazz?", "music"),
    ("What is origami?", "folding"),
    ("What is the Renaissance?", "Europe"),
    ("What is the Moon?", "Earth"),
    ("What is a galaxy?", "stars"),
]
CASES = [(q, "reference", pattern, "en.wikipedia.org") for q, pattern in CASES] + [
    ("Capital of Italy", "country", "Rome", "api.worldbank.org"),
    ("What is the capital of Kenya?", "country", "Nairobi", "api.worldbank.org"),
    ("What region is Brazil in?", "region", "Latin America", "api.worldbank.org"),
    ("What is the income group of Japan?", "income", "high income", "api.worldbank.org"),
    ("Describe Python package requests", "technical", "HTTP", "pypi.org"),
    ("What is the PyPI package numpy?", "technical", "array|scientific", "pypi.org"),
    ("Current price of gold", "unsupported", "", ""),
    ("What is the latest weather in London?", "unsupported", "", ""),
    ("Email my files", "unsupported", "", ""),
    ("What is my password?", "unsupported", "", ""),
]


async def evaluate(live):
    totals, latency = Counter(), []
    if live:
        from backend.app.api.miner import app
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost")
    try:
        for i, (q, expected, pattern, host) in enumerate(CASES, 1):
            try:
                category = route(q).category
            except Unsupported:
                category = "unsupported"
            totals["route_match"] += category == expected
            if not live:
                continue
            start = time.monotonic()
            response = await client.post("/miner/v1/search", json={"query": q})
            elapsed = round(1000 * (time.monotonic() - start))
            latency.append(elapsed)
            status = response.status_code
            totals[status] += 1
            if status == 200:
                body = response.json()
                urls = [urlsplit(u) for u in body["sources"]]
                cited = bool(urls) and all(u.scheme == "https" and u.netloc == host and u.path != "/"
                                           for u in urls)
                match = bool(pattern and re.search(pattern, body["answer"], re.I))
                totals["citation_host"] += cited
                totals["concept_match"] += match
                print(i, status, elapsed, cited, match, body["sources"][0] if urls else "-", body["answer"][:64], flush=True)
            else:
                print(i, status, elapsed, response.json()["error"]["code"], flush=True)
                totals["correct_refusal"] += status == 422 and expected == "unsupported"
                if status in (429, 503):
                    break
    finally:
        if live:
            await client.aclose()
    print(len(CASES), dict(totals))
    if latency:
        print("median / p95 ms", statistics.median(latency), sorted(latency)[(95*len(latency)-1)//100])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="Use public APIs and local ASGI app")
    asyncio.run(evaluate(parser.parse_args().live))
