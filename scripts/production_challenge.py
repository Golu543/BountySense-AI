"""Run with python -m scripts.production_challenge. Review JSON lines manually."""
import asyncio
import json
import logging
import os
from tempfile import TemporaryDirectory
import time

import httpx

REGRESSIONS = [
    "What is the latest version of FastAPI?",
    "What is the latest release of pallets/flask?",
    "What are the latest earthquakes reported by USGS?",
    "Who is the current CEO of Microsoft?",
    "Find recent Python developer bounties",
]
QUESTIONS = [
    "Could you find the latest release for vitalik/django-ninja?",
    "What does DNS stand for?",
    "Who is the CEO of Apple today?",
    "How many people lived in Kenya in 2022?",
    "Explain the greenhouse effect.",
    "What is the latest stable version of httpcore?",
    "Which GitHub release is latest for pydantic/pydantic?",
    "Show recent commits on rust-lang/rust.",
    "List recent GitHub activity for golang/go",
    "Look up the current PyPI version of uvicorn.",
    "Can you find bounties for TypeScript developers?",
    "Show recent open source Go bounties over $50",
    "What is the capital of Botswana?",
    "What's the capital city of New Zealand?",
    "Where is Lake Titicaca located?",
    "Which region is Peru in?",
    "Tell me about geothermal energy",
    "Define a quasar.",
    "Who was Rosalind Franklin?",
    "When was Charles Darwin born?",
    "How many moons does Neptune have?",
    "Why do tides occur?",
    "Who invented the telephone?",
    "Describe a compiler",
    "What is the Python package attrs?",
    "What is the latest population of Brazil?",
    "What was the GDP of Japan in 2023?",
    "What is the income group of Bolivia?",
    "What is the latest ECB reference rate of EUR to CHF?",
    "List the most recent USGS earthquakes worldwide.",
    "How many magnitude 2.5+ earthquakes were recorded worldwide in the last day?",
    "Where was the latest earthquake reported by the USGS?",
    "Find studies about coral bleaching",
    "List recent research papers on battery recycling",
    "Find papers on quantum optics published between 2022 and 2024",
    "What is new in space exploration this week?",
    "Find recent news about electric aircraft",
    "Where is UNESCO headquartered?",
    "Who is the current chief executive officer of Amazon?",
    "When was the United Nations founded?",
]
CONTROLS = ["Who is the current CEO?", "What is Mercury?", "Find my private account password"]


async def run(directory):
    for name in ("TAVILY_API_KEY", "BRAVE_SEARCH_API_KEY", "GITHUB_TOKEN"):
        os.environ.pop(name, None)
    os.environ.update(BOUNTYSENSE_DB=os.path.join(directory, "public.sqlite3"),
                      BOUNTYSENSE_HOSTS="localhost", BOUNTYSENSE_SEARCH_RPM="6",
                      BOUNTYSENSE_CHECKS="4", BOUNTYSENSE_PAGES="2", BOUNTYSENSE_TTL="600")
    from backend.app.api import production
    production.check_storage(production.miner.provider.github.store)
    app = production.create_app()
    logging.basicConfig(format="%(message)s")
    production.log.setLevel(logging.INFO)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                 base_url="http://localhost") as client:
        starts = []
        for group, cases in (("previous", REGRESSIONS), ("new", QUESTIONS), ("control", CONTROLS)):
            for i, query in enumerate(cases, 1):
                if len(starts) >= 6:
                    await asyncio.sleep(max(0, starts[-6] + 60.2 - time.monotonic()))
                starts.append(time.monotonic())
                response = await client.post("/miner/v1/search", json={"query": query})
                print(json.dumps(dict(group=group, i=i, query=query, status=response.status_code,
                                      ms=round(1000 * (time.monotonic() - starts[-1])),
                                      id=response.headers["x-request-id"], data=response.json())),
                      flush=True)


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        asyncio.run(run(directory))
