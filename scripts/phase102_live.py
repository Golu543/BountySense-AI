"""Explicit anonymous evaluation. Measure the existing ASGI endpoints and SQLite reuse."""
import argparse
import asyncio
from collections import Counter
from datetime import datetime, timezone
from math import ceil
import os
from pathlib import Path
import socket
from statistics import median
from tempfile import TemporaryDirectory
from time import monotonic, time
from unittest.mock import patch

import httpx

from backend.app.integrations.github.miner import GitHub
from backend.app.integrations.github.storage import Store
from backend.app.integrations.github.verify import ISSUE
from backend.app.services.telegraph import SearchAnswer
from scripts.phase10_live import CASES


class Measurement(GitHub):
    def __init__(self, path):
        super().__init__(store=Store(path), checks=4, pages=1, diversify=True, ttl=600)
        self.items = {}
        self.pages_read = []
        self.lookups = Counter()

    def current(self, items, sample):
        selected = super().current(items, sample)
        self.items = {i["id"]: i for i in selected}
        return selected

    def cached(self, key, sample):
        value = super().cached(key, sample)
        if key.startswith(("search91:", "issue101:", "board91:")):
            self.lookups["miss" if value is None else "hit"] += 1
        return value

    async def read(self, client, url, **params):
        data, more = await super().read(client, url, **params)
        if url.endswith("/timeline"):
            self.pages_read.append((url, params["page"], more))
        return data, more


def check(data):
    coverage = data["coverage"]
    assert sum(coverage["funnel"].values()) == coverage["discovered"]
    ranked = data["opportunities"]
    assert len(set(row["url"] for row in ranked)) == len(ranked)
    for row in ranked:
        assert row["availability"] == "available_for_review" and row["coverage_complete"]
        assert row["reward_source"] in row["evidence_sources"]
        assert row["priority_score"] == sum(row["breakdown"].values())
        assert row["currency"] == "USD" and row["payment"] == "unverified"
    assert all(row["reason"] and row["priority_score"] is None for row in data["held"])


async def wait_search(gh):
    quota = gh.quota.status()["search"]
    delay = quota["wait"]
    if quota["remaining"] in (1, 2):
        delay = max(delay, quota["reset"] - time() + 1)
    if delay > 65:
        raise RuntimeError("search cooldown exceeds evaluation window")
    if delay > 0:
        print("waiting for search quota", round(delay, 1))
        await asyncio.sleep(delay)


async def evaluate(path):
    from backend.app.api import miner

    previous = {}
    seen = set()
    calls = Counter()
    elapsed = []
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=miner.app),
                                 base_url="http://local") as client:
        for endpoint in ("/health", "/ready", "/v1/demo"):
            response = await client.get(endpoint)
            response.raise_for_status()
            data = response.json()
            if endpoint == "/v1/demo":
                assert data["mode"] == "synthetic" and [r["priority"] for r in data["ranked"]] == [95, 85]
            print(endpoint, response.status_code, data.get("status", data.get("mode")), data.get("version"))
        for number in range(1, 4):
            gh = Measurement(path)
            ids, repos, counts, reasons = set(), set(), Counter(), Counter()
            times = []
            print("pass", number, datetime.now(timezone.utc).isoformat())
            for skill, options in CASES:
                if number == 1:
                    await wait_search(gh)
                remaining = gh.quota.status()["core"]["remaining"]
                if number > 1 and (calls["core_calls"] + gh.stats["core_calls"] >= 32
                                   or remaining is not None and remaining < 21):
                    print("stopping before next profile to reserve evidence quota")
                    break
                start = monotonic()
                before, lookups = gh.stats.copy(), gh.lookups.copy()
                gh.pages_read.clear()
                with patch.object(miner.provider, "github", gh):
                    response = await client.post("/v3/opportunities", json=dict(skills=[skill], **options))
                seconds = round(monotonic() - start, 3)
                delta = gh.stats - before
                print(skill, response.status_code, seconds, "search/core", delta["search_calls"],
                      delta["core_calls"], "cache", dict(gh.lookups - lookups))
                if response.status_code != 200:
                    continue
                times.append(seconds)
                result = response.json()
                check(result)
                coverage = result["coverage"]
                assert len(gh.items) == coverage["discovered"]
                ids.update(gh.items)
                repos.update(ISSUE.fullmatch(i["html_url"])[1].lower() for i in gh.items.values())
                counts.update(coverage["funnel"])
                reasons.update(coverage["rejected"])
                print("coverage", coverage["discovered"], coverage["repositories"], coverage["funnel"],
                      coverage["rejected"], "limited/more/errors", coverage["limited"],
                      coverage["more"], coverage["failures"])
                prior = previous.get(skill, {})
                rows = {r["url"]: r for r in result["opportunities"] + result["held"]}
                for url, row in rows.items():
                    if prior.get(url) == row or row["availability"] == "assigned":
                        continue
                    print(url, row["availability"], row["reason"], row["reward"],
                          row["coverage_complete"], row["last_verified_at"])
                previous[skill] = rows
                for url, page, more in gh.pages_read:
                    if page > 1 or more or (url, page) in seen:
                        print("timeline", url, page, "more", more, "repeat", (url, page) in seen)
                    seen.add((url, page))
            calls.update(gh.stats)
            elapsed.extend(times)
            print("summary", len(times), len(ids), len(repos), dict(counts), dict(reasons),
                  dict(gh.stats), dict(gh.lookups), "remaining", gh.quota.status()["core"]["remaining"])
            if times:
                print("median/p95", median(times), sorted(times)[ceil(.95 * len(times)) - 1])
            if len(times) != 6 or not gh.stats["timeline_pages"] or not (counts["pending"] or counts["incomplete"]):
                break
        print("all profiles", len(elapsed), dict(calls), "unique timeline pages", len(seen))
        await wait_search(gh)
        remaining = gh.quota.status()["core"]["remaining"]
        if remaining is not None and remaining < 6:
            return
        before = gh.stats.copy()
        with patch.object(miner.provider, "github", gh):
            response = await client.post("/miner/v1/search", json={"query": "Python bounties above $100"})
        print("Telegraph", response.status_code, dict(gh.stats - before))
        if response.status_code == 200:
            answer = SearchAnswer.model_validate(response.json())
            assert set(response.json()) == {"answer", "sources", "brief"}
            assert all(s.startswith("https://github.com/") for s in answer.sources)
            print("brief length", len(answer.brief), "sources", answer.sources,
                  "advertisements", answer.answer.count(" advertised "),
                  "partial", "Coverage: partial" in answer.answer)
            for url in answer.sources:
                if url in previous.get("python", {}):
                    print("common", url, previous["python"][url]["availability"],
                          "excluded", "excluded for" in answer.answer)


async def focused(path):
    """Separate recovery check with a real loopback server and two repository controls."""
    import uvicorn
    from backend.app.api import miner
    from backend.app.services.opportunities import Profile, report

    gh = Measurement(path)
    config = uvicorn.Config("backend.app.api.miner:app", log_level="error", access_log=False)
    server = uvicorn.Server(config)
    with socket.socket() as sock, patch.object(miner.provider, "github", gh):
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    if task.done():
                        await task
                        raise RuntimeError("Loopback server unavailable")
                    await asyncio.sleep(.05)
            async with httpx.AsyncClient(base_url=url, timeout=40, trust_env=False) as client:
                for endpoint in ("/health", "/ready", "/v1/demo"):
                    response = await client.get(endpoint)
                    response.raise_for_status()
                    data = response.json()
                    print(endpoint, response.status_code, data.get("status", data.get("mode")))
                for n in range(4):
                    gh.pages_read.clear()
                    response = await client.post("/v3/opportunities", json={"skills": ["react"],
                                                                           "difficulty": "beginner"})
                    response.raise_for_status()
                    data = response.json()
                    check(data)
                    print("react", n + 1, response.status_code, data["coverage"]["funnel"],
                          data["coverage"]["failures"], gh.pages_read)
                    if not gh.pages_read or data["coverage"]["limited"]:
                        break
                await wait_search(gh)
                response = await client.post("/miner/v1/search", json={"query": "Beginner friendly React issues"})
                response.raise_for_status()
                answer = SearchAnswer.model_validate(response.json())
                assert set(response.json()) == {"answer", "brief", "sources"}
                print("miner", response.status_code, len(answer.brief), answer.sources,
                      "advertisements", answer.answer.count(" advertised "), dict(gh.stats))
        finally:
            server.should_exit = True
            await task

    for repo, skill in (("firecrawl/firecrawl", "typescript"), ("remotion-dev/remotion", "python")):
        await wait_search(gh)
        before = gh.stats.copy()
        query = f"is:issue is:open is:public no:assignee repo:{repo} bounty"
        # Only replace discovery terms. Reuse all payment, eligibility and ranking gates.
        with patch.object(gh, "queries", return_value=[query]):
            data = report(await gh.search(Profile(skills=[skill])))
        check(data)
        print(repo, data["coverage"], dict(gh.stats - before))
        for row in data["opportunities"] + data["held"]:
            print(row["url"], row["availability"], row["reason"], row["reward_source"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--focused", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        db = Path(folder) / "public.sqlite3"
        with patch.dict(os.environ, {"BOUNTYSENSE_DB": str(db), "GITHUB_TOKEN": ""}):
            asyncio.run(focused(db) if args.focused else evaluate(db))
