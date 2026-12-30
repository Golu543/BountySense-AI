"""Offline SQLite, quota, recovery, diagnostics and ranking checks."""
import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

import httpx
import pytest

from backend.app.api import miner
from backend.app.integrations.github import boards
from backend.app.integrations.github.miner import GitHub
from backend.app.integrations.github.quota import Budget, Limited
from backend.app.integrations.github.storage import Busy, Store
from backend.app.services.miner_query import parse
from backend.app.services.telegraph import BountyProvider
from backend.tests.test_miner import Fake, issue, call
from scripts.phase9_benchmark import CASES, measure

PY = parse("Find Python bounties above $100")


def engine(tmp_path, fake, **kwargs):
    return GitHub(httpx.MockTransport(fake), store=Store(tmp_path / "cache.sqlite"), **kwargs)


def test_process_restart_and_continuation(tmp_path):
    script = """
import asyncio, httpx, sys
from backend.app.integrations.github.miner import GitHub
from backend.app.integrations.github.storage import Store
from backend.app.services.miner_query import parse
from backend.tests.test_miner import Fake, issue
fake = Fake(items=[issue()], more=sys.argv[2]=='first')
gh = GitHub(httpx.MockTransport(fake), store=Store(sys.argv[1]))
s = asyncio.run(gh.search(parse('Python bounties')))
print(len(fake.queries), ''.join(fake.pages), len(s.matches))
"""
    def child(phase):
        return subprocess.check_output([sys.executable, "-c", script, str(tmp_path / "test.sqlite"),
                                        phase], cwd=Path(__file__).parents[2], text=True).strip()
    assert child("first") == "2 1 0"
    assert child("next") == "0 2 1"
    assert child("cached") == "0  1"


def test_expiry_and_history(tmp_path):
    fake = Fake(items=[issue()])
    gh = engine(tmp_path, fake)
    assert asyncio.run(gh.search(PY)).matches
    with gh.store.transaction() as db:
        db.execute("UPDATE cache SET at=at-600")
    fake.items = [issue(body="Bounty withdrawn")]
    assert not asyncio.run(engine(tmp_path, fake).search(PY)).matches
    assert len(fake.queries) == 4
    with gh.store.transaction() as db:
        assert db.execute("SELECT issue,complete FROM history").fetchall() == [(1, 1)]


def test_overlapping_query_and_filters(tmp_path):
    fake = Fake(items=[issue()])
    assert asyncio.run(engine(tmp_path, fake).search(PY)).matches
    other = parse("Python bounties above $250")
    assert not asyncio.run(engine(tmp_path, fake).search(other)).matches
    assert len(fake.timelines) == 1
    fake.items[0].update(updated_at="2026-12-28T00:00:00Z", body="Bounty expired")
    asyncio.run(engine(tmp_path, fake).search(parse("Rust bounties")))
    assert not asyncio.run(engine(tmp_path, fake).search(PY)).matches


def test_persistent_cursor(tmp_path):
    def page(request):
        if request.url.path == "/search/issues":
            n = int(request.url.params["page"])
            return httpx.Response(200, json=dict(items=[issue(n)], total_count=34,
                                                  incomplete_results=False))
        return httpx.Response(200, json=[])
    assert asyncio.run(engine(tmp_path, page).search(PY)).page == 1
    assert asyncio.run(engine(tmp_path, page).search(PY)).page == 2
    assert asyncio.run(engine(tmp_path, page).search(parse("Python bounties"))).page == 1


def test_schema_and_bounds(tmp_path):
    store = Store(tmp_path / "x.sqlite")
    for i in range(163):
        store.put(str(i), time.time(), [i])
    assert len(store.load(60)) == 160
    with store.transaction() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2
        db.execute("PRAGMA user_version=1")
    with pytest.raises(sqlite3.DatabaseError):
        store.load(60)
    from backend.app.integrations.github.storage import migrate_v1
    migrate_v1(store.path)
    assert not store.load(60)
    with store.transaction() as db:
        db.execute("PRAGMA user_version=3")
    with pytest.raises(sqlite3.DatabaseError):
        store.load(60)


def test_worker_contention_and_crash_recovery(tmp_path):
    gh = engine(tmp_path, Fake())
    with gh.store.scan(), ThreadPoolExecutor(max_workers=1) as pool:
        with pytest.raises(Busy):
            pool.submit(asyncio.run, engine(tmp_path, Fake()).search(PY)).result()
    with gh.store.transaction() as db:
        db.execute("INSERT INTO lease VALUES(1,'stale',0)")
    assert asyncio.run(gh.search(PY)).scanned == 0


def test_separate_persistent_primary_limits(tmp_path):
    store = Store(tmp_path / "budget.sqlite")
    now = int(time.time())
    Budget(store).observe("search", httpx.Response(200, headers={
        "x-ratelimit-remaining": "0", "x-ratelimit-reset": str(now + 90)}))
    other = Budget(store)
    other.reserve("core")
    with pytest.raises(Limited):
        other.reserve("search")
    assert other.status()["search"]["wait"] >= 89


def test_last_quota_reserved_once(tmp_path):
    store = Store(tmp_path / "quota.sqlite")
    Budget(store).observe("core", httpx.Response(200, headers={
        "x-ratelimit-remaining": "1", "x-ratelimit-reset": str(int(time.time()) + 90)}))

    def reserve(_):
        try:
            Budget(store).reserve("core")
            return True
        except Limited:
            return False
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(reserve, range(4))) == 1


def test_single_bucket_exhaustion_preserves_partial_service(tmp_path, monkeypatch):
    # Search can still cite exclusions without spending the exhausted core budget.
    row = issue(body="Bounty $70 credits")
    gh = engine(tmp_path, Fake(items=[row]))
    monkeypatch.setattr(miner, "provider", BountyProvider(gh))
    gh.quota.observe("core", httpx.Response(200, headers={"x-ratelimit-remaining": "0"}))
    assert call(path="/ready").json()["status"] == "degraded"
    response = call()
    assert response.status_code == 200
    assert row["html_url"] in response.json()["sources"] and gh.stats["core_calls"] == 0


def test_data_minimization(tmp_path):
    fake = Fake(items=[issue(user={"type": "User", "login": "unused_login"},
                             extra_field="unused_metadata")])
    gh = engine(tmp_path, fake)
    assert asyncio.run(gh.search(PY)).complete
    data = str(gh.store.load(60))
    assert "unused_login" not in data and "unused_metadata" not in data


def test_secondary_backoff_and_recovery(monkeypatch):
    budget = Budget()
    now = [1000]
    monkeypatch.setattr(time, "time", lambda: now[0])
    for wait in (60, 120, 240, 480, 960, 960):
        with pytest.raises(Limited):
            budget.observe("core", httpx.Response(429))
        assert budget.status()["search"]["wait"] == wait
        now[0] += wait
        budget.reserve("core")
    budget.observe("core", httpx.Response(200))
    assert budget.status()["core"]["wait"] == 0


def test_interrupted_scan_preserves_completed_results(tmp_path):
    fake = Fake(items=[issue(), issue(2)])
    blocked = []
    def handler(request):
        if request.url.path.endswith("/2/timeline"):
            blocked.append(1)
            return httpx.Response(403, headers={"x-ratelimit-remaining": "0",
                                               "x-ratelimit-reset": str(int(time.time()) + 90)})
        return fake(request)
    for _ in range(2):
        result = asyncio.run(engine(tmp_path, handler).search(PY))
        assert result.pending == result.complete == len(result.matches) == 1
        assert result.partial and result.limited
    assert len(blocked) == 1


def test_partial_search(tmp_path):
    fake = Fake(items=[issue()])
    def handler(request):
        if "in:title" in request.url.params.get("q", ""):
            return httpx.Response(429, headers={"x-ratelimit-remaining": "0"})
        return fake(request)
    sample = asyncio.run(engine(tmp_path, handler).search(PY))
    assert sample.partial and sample.limited and len(sample.matches) == 1


@pytest.mark.parametrize("body", ["Bounty $350 pending funding", "Bounty $350\nReward expired",
                                  "Reward $350\nOffer has been withdrawn", "Bounty $350 not yet funded"])
def test_no_false_offer(tmp_path, body):
    sample = asyncio.run(engine(tmp_path, Fake(items=[issue(body=body)])).search(PY))
    assert not sample.matches


def test_board_references_are_separate(tmp_path):
    raw = b"## Currently open\n### " + bytes([96]) + b"[bounty] fix" + bytes([96]) + b" - $250\n"
    data = dict(type="file", path="BOUNTIES.md", encoding="base64", size=len(raw),
                content=base64.b64encode(raw).decode(),
                html_url="https://github.com/acme/lib1/blob/main/BOUNTIES.md")
    fake = Fake(items=[issue(title="[bounty] fix", body="Claim from BOUNTIES.md",
                             author_association="NONE")])
    def handler(request):
        if request.url.path.endswith("/BOUNTIES.md"):
            return httpx.Response(200, json=data)
        return fake(request)
    sample = asyncio.run(engine(tmp_path, handler, diversify=True).search(PY))
    assert sample.board[0][1] == "250" and not sample.matches
    with pytest.raises(ValueError):
        boards.listings(data | {"html_url": "https://example.org"}, "acme/lib1")


def test_diagnostics_and_auth_isolation(tmp_path, monkeypatch):
    marker = "dummy-marker"
    def handler(request):
        assert request.url.host == "api.github.com"
        assert request.headers["authorization"] == "Bearer " + marker
        if request.url.path.endswith("/timeline"):
            return httpx.Response(200, json=[])
        return httpx.Response(200, json=dict(items=[issue()], total_count=1, incomplete_results=False))
    gh = engine(tmp_path, handler, token=marker)
    monkeypatch.setattr(miner, "provider", BountyProvider(gh))
    response = call()
    assert response.status_code == 200 and response.headers["server-timing"]
    assert issue()["html_url"] in response.json()["sources"]
    stats = call(path="/diagnostics")
    assert stats.headers["x-request-id"] != response.headers["x-request-id"]
    assert marker not in stats.text and "Python" not in stats.text
    assert marker.encode() not in gh.store.path.read_bytes()


def test_malformed_timeline_not_saved(tmp_path):
    fake = Fake(items=[issue()], events=[{"event": "commented", "id": "bad"}])
    with pytest.raises(ValueError):
        asyncio.run(engine(tmp_path, fake).search(PY))
    fake.events = []
    assert asyncio.run(engine(tmp_path, fake).search(PY)).complete == 1


def test_priority_independent_of_evidence(tmp_path):
    now = datetime.now(timezone.utc).isoformat()
    fake = Fake(items=[issue(updated_at="2020-01-01T00:00:00Z"),
                       issue(2, updated_at=now, title="Python parser")])
    top, lower = asyncio.run(engine(tmp_path, fake).search(PY)).matches
    assert top["priority"] > lower["priority"] and top["evidence"] == lower["evidence"]
    assert top["breakdown"]["freshness"] == 10 and lower["breakdown"]["freshness"] == 0


def test_phase9_corpus():
    from scripts.phase8_benchmark import CASES as old
    assert not {c[0].casefold() for c in CASES} & {c[1].casefold() for c in old}
    result = asyncio.run(measure())
    assert result["cases"] >= 30 and not result["mismatches"]
