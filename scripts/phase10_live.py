"""Explicit opt-in, anonymous public GETs. Print counts and canonical issue links only."""
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, time

from backend.app.integrations.github.miner import GitHub
from backend.app.integrations.github.storage import Store
from backend.app.services.opportunities import Profile, report

CASES = [
    ("python", dict(minimum_reward=100.01)),
    ("react", dict(difficulty="beginner")),
    ("fastapi", dict(competition="low")),
    ("typescript", dict(minimum_reward=50, maximum_reward=500)),
    ("machine learning", {}),
    ("c++", dict(difficulty="beginner")),
]


async def run(path, checks=4):
    github = GitHub(store=Store(path), checks=checks, pages=1, diversify=True, ttl=600)
    for skill, options in CASES:
        quota = github.quota.status()["search"]
        wait = quota["wait"]
        if quota["remaining"] in (1, 2):
            wait = max(wait, quota["reset"] - time() + 1)
        if 0 < wait <= 65:
            await asyncio.sleep(wait)
        start = monotonic()
        before = github.stats.copy()
        try:
            data = report(await github.search(Profile(skills=[skill], **options)))
            print(skill, data["coverage"])
            for section in ("opportunities", "held"):
                for row in (r for r in data[section] if r["availability"] != "assigned"):
                    print(row["url"], row["availability"], row["reason"], row["reward_source"])
        except Exception as exc:
            print(skill, "failed", type(exc).__name__)
        delta = github.stats - before
        print("search/core/seconds", delta["search_calls"], delta["core_calls"],
              round(monotonic() - start, 2), flush=True)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(run(Path(tmp) / "phase10.sqlite3"))
