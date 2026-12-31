"""Anonymous local ASGI challenge. Use only with public sources and no credentials."""
import asyncio
import os
import re
import statistics
import time
from collections import Counter
from urllib.parse import urlsplit

import httpx

# Fresh prompts with fixed answer markers. Never imported by the application.
CASES = [
    ("What is the latest stable version of rich?", "rich version [0-9]"),
    ("Give me the latest version of jinja2", "jinja2 version [0-9]"),
    ("Which version of click is latest on PyPI?", "click version [0-9]"),
    ("Show me the latest GitHub release of psf/requests", "latest release of psf/requests"),
    ("What is the most recent release of encode/httpx?", "latest release of encode/httpx"),
    ("List the recent commits in pallets/werkzeug", "default branch of pallets/werkzeug"),
    ("How many earthquakes of magnitude 4.5 or higher occurred worldwide in the past 24 hours?", "USGS"),
    ("What is the latest ECB reference rate of EUR to SEK?", "SEK"),
    ("What is the capital of Uruguay?", "Montevideo"),
    ("Which region is Vietnam in?", "East Asia"),
    ("What is the income group of Australia?", "high income"),
    ("Can you tell me the capital of Senegal?", "Dakar"),
    ("Find research papers on wind energy since 2025", "wind energy"),
    ("Show me recent papers on urban heat", "urban heat"),
    ("List papers on deep learning published this month", "deep learning"),
    ("What is a pulsar?", "neutron star"),
    ("Please explain platelets", "blood"),
    ("Tell me about the Andromeda Galaxy", "galaxy"),
    ("Who was Emmy Noether?", "mathematician"),
    ("Where is Mount Fuji located?", "Japan"),
    ("How does a refrigerator work?", "heat|cooling"),
    ("Why is the sky blue?", "scattering"),
    ("Who invented the World Wide Web?", "Berners-Lee"),
    ("What causes a lunar eclipse?", "shadow"),
    ("Which planet is known as the red planet?", "Mars"),
    ("What does HTTP stand for?", "Hypertext Transfer Protocol"),
    ("How does a solar cell generate electricity?", "photovoltaic"),
    ("Which ocean is the deepest?", "Pacific"),
    ("Find recent Rust bounties above $75", "coverage:"),
    ("Show me React opportunities posted today", "coverage:"),
    ("Find Python and Go bounties without review", None),
    ("What is the current private login code?", None),
]


async def run(cases):
    keys = ("TAVILY_API_KEY", "BRAVE_SEARCH_API_KEY", "GITHUB_TOKEN")
    if any(os.getenv(name) for name in keys) or not os.getenv("BOUNTYSENSE_DB"):
        raise SystemExit("Use an isolated database and no provider credentials")
    from backend.app.api.miner import app
    from backend.app.api.production import Guard
    # Exercise a fresh production budget on the first five sequential questions.
    guarded = Guard(app, ["localhost"], 6)
    times, counts = [], Counter()
    async with (
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as client,
        httpx.AsyncClient(transport=httpx.ASGITransport(app=guarded), base_url="http://localhost") as first,
    ):
        for i, (q, marker) in enumerate(cases, 1):
            start = time.monotonic()
            response = await (first if i <= 5 else client).post("/miner/v1/search", json={"query": q})
            times.append(round(1000 * (time.monotonic() - start)))
            data = response.json()
            status = response.status_code
            counts[status] += 1
            if status == 200:
                urls = data["sources"]
                assert set(data) == {"answer", "sources", "brief"} and isinstance(urls, list)
                assert len(data["brief"]) <= 80 and data["brief"].endswith(".")
                assert not re.search(r"[!?\n]|[.] ", data["brief"])
                assert all(urlsplit(u).scheme == "https" and urlsplit(u).hostname for u in urls)
                counts["cited"] += bool(urls)
                hit = bool(marker and re.search(marker, data["answer"], re.I))
                counts["markers"] += hit
                if marker == "coverage:":
                    counts["coverage_reports"] += 1
                print(i, hit, data["brief"], urls[:1], data["answer"][:200] if 20 <= i <= 28 else "", flush=True)
            else:
                code = data["error"]["code"]
                counts[code] += 1
                print(i, status, code, flush=True)
                if status in (429, 503):
                    break
    print(dict(counts), "median/max ms", statistics.median(times), max(times))


if __name__ == "__main__":
    asyncio.run(run(CASES))
