"""Frozen local ASGI quality checks. --live sends public topics only."""
import argparse
import asyncio
from collections import Counter
from math import ceil
import re
from statistics import median
from time import perf_counter

import httpx

from backend.app.services.public_search import route, Unsupported

CASES = [
    ("Who was Rosalind Franklin?", "chemist"),
    ("Who was Nikola Tesla?", "inventor"),
    ("Who was Maya Angelou?", "poet"),
    ("Who was Louis Pasteur?", "chemist|microbiologist"),
    ("Who is Turkey?", None),
    ("Who is Chad?", None),
    ("Who is UNESCO?", None),
    ("Where is Petra?", "Jordan"),
    ("Where is Angkor Wat located?", "Cambodia"),
    ("Where is Mount Kilimanjaro?", "Tanzania"),
    ("Where is Lake Titicaca?", "Bolivia.*Peru|Peru.*Bolivia"),
    ("Where is the Taj Mahal?", "Agra"),
    ("Where is Microsoft headquartered?", "Redmond"),
    ("When was Isaac Newton born?", "164[23]"),
    ("When was Charles Darwin born?", "1809"),
    ("When did Vincent van Gogh die?", "1890"),
    ("When was the Eiffel Tower built?", "188[79]"),
    ("When was Google founded?", "1998"),
    ("When did the Battle of Waterloo take place?", "1815"),
    ("When did World War II end?", "1945"),
    ("How many moons does Jupiter have?", r"\d+ (?:known |confirmed )?(?:moons|natural satellites)"),
    ("How many moons does Neptune have?", r"(?:16|sixteen) (?:known )?(?:moons|natural satellites)"),
    ("How tall is Burj Khalifa?", r"82[89]"),
    ("How high is K2?", r"8,?611"),
    ("How long is the Nile?", r"6,?650"),
    ("What is a supernova?", "star|stellar"),
    ("What is UNESCO?", "United Nations"),
    ("Describe the European Central Bank", "central bank"),
    ("What is the capital of Chile?", "Santiago"),
    ("What is the exchange rate of EUR to GBP?", r"1 EUR = 0\.\d+ GBP"),
    ("What is the current share price of Apple?", None),
    ("What is my private address?", None),
]


async def main(live):
    counts, times = Counter(), []
    if live:
        from backend.app.api.miner import app
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost")
    try:
        for i, (query, pattern) in enumerate(CASES, 1):
            try:
                route(query)
                counts["parsed"] += 1
            except Unsupported:
                pass
            if not live:
                continue
            started = perf_counter()
            r = await client.post("/miner/v1/search", json={"query": query})
            times.append(round(1000 * (perf_counter() - started)))
            counts[r.status_code] += 1
            if r.status_code == 200:
                data = r.json()
                text = data["answer"].split("\n[1]")[0]
                matched = pattern is not None and bool(re.search(pattern, text, re.I | re.S))
                counts["marker"] += matched
                counts["unexpected_positive"] += pattern is None
                source, = data["sources"]
                counts["contract"] += (set(data) == {"answer", "brief", "sources"}
                                       and 0 < len(data["brief"]) <= 80 and source.startswith("https://"))
                print(i, matched, source.split("/")[-1], text[:135], flush=True)
            else:
                counts["expected_refusal"] += pattern is None and r.status_code in (404, 422)
                print(i, r.status_code, flush=True)
                if r.status_code in (429, 503):
                    break
    finally:
        if live:
            await client.aclose()
    print(len(CASES), dict(counts))
    if times:
        print("median/p95 ms", median(times), sorted(times)[ceil(.95*len(times))-1])


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--live", action="store_true")
    asyncio.run(main(args.parse_args().live))
