"""Phase 9.1 adversarial regressions. All transports and databases are isolated."""
import asyncio
import base64
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import subprocess
import time

import httpx
import pytest

from backend.app.api import miner
from backend.app.integrations.github.miner import GitHub
from backend.app.integrations.github.quota import Budget
from backend.app.integrations.github.storage import Busy, Store
from backend.app.services.miner_query import parse
from backend.app.services.telegraph import BountyProvider, SearchAnswer
from backend.tests.test_miner import Fake, issue, comment, call
from scripts import phase9_benchmark as bench


def scan(tmp_path, handler, query="Python bounties", **options):
    gh = GitHub(httpx.MockTransport(handler), store=Store(tmp_path / "test.db"), **options)
    return asyncio.run(gh.search(parse(query)))


@pytest.mark.parametrize("text", [
    "Bounty $150 was paid yesterday", "Bounty $150 in credits",
    "Bounty $150 if we get funding", "We paid $150 for this bounty",
    "Bounty $150 is not offered", "Bounty $150 in store credit",
])
def test_h01_false_rewards(tmp_path, text):
    assert not scan(tmp_path, Fake(items=[issue(body=text)])).matches


@pytest.mark.parametrize("stamp", ["2026-12-28T00:00:00Z", "2026-12-27T00:00:00Z"])
def test_h02_no_resurrection(tmp_path, stamp):
    old = Fake(items=[issue()])
    assert scan(tmp_path, old).matches
    changed = Fake(items=[issue(updated_at=stamp, body="Bounty withdrawn")])
    assert not scan(tmp_path, changed, "Rust bounties").matches
    assert not scan(tmp_path, old, "Go bounties").matches


def test_h03_restart_many_pages(tmp_path):
    row = issue(comments=3)
    seen = []
    def serve(request):
        if request.url.path == "/search/issues":
            return Fake(items=[row])(request)
        n = int(request.url.params["page"])
        seen.append(n)
        event = dict(comment(row, "/claim"), id=n)
        headers = {"link": '<https://api.github.com/next>; rel="next"'} if n < 4 else {}
        return httpx.Response(200, json=[event if n != 3 else dict(event, id=2)], headers=headers)
    for _ in range(3):
        assert scan(tmp_path, serve, checks=1).partial
    result = scan(tmp_path, serve, checks=1)
    assert seen == [1, 2, 3, 4]
    assert result.matches[0]["proposal_signals"] == 3
    assert scan(tmp_path, serve).complete == 1 and len(seen) == 4


def limit(remaining, reset):
    return httpx.Response(200, headers={"x-ratelimit-remaining": str(remaining),
                                        "x-ratelimit-reset": str(reset)})


def test_m01_inverted_responses(tmp_path):
    budget = Budget(Store(tmp_path / "q.db"))
    reset = int(time.time()) + 100
    budget.observe("core", limit(5, reset))
    budget.reserve("core")
    budget.reserve("core")
    budget.observe("core", limit(3, reset))
    budget.observe("core", limit(4, reset))
    assert budget.status()["core"]["remaining"] == 3


def test_m01_old_window_does_not_close_new_one(monkeypatch):
    monkeypatch.setattr(time, "time", lambda: 1100)
    b = Budget()
    b.observe("core", limit(57, 1300))
    b.observe("core", limit(0, 1000))
    assert b.status()["core"] == {"remaining": 57, "reset": 1300, "wait": 0}


@pytest.mark.parametrize("text", ["Is the bounty claimed?", "Was the bounty withdrawn?",
                                  "Is this reward already paid?"])
def test_m02_questions(tmp_path, text):
    row = issue(comments=1)
    event = dict(comment(row, text), author_association="NONE")
    assert scan(tmp_path, Fake(items=[row], events=[event])).matches


@pytest.mark.parametrize("change", ["amount", "currency", "eligibility", "citation", "role", "reason"])
def test_m03_detect_mutations(monkeypatch, change):
    original = BountyProvider.search
    async def corrupted(self, prompt):
        result = await original(self, prompt)
        if change == "citation":
            result.sources.append("https://example.invalid/forged")
        else:
            before, after = {
                "amount": ("advertised $125", "advertised $1250"),
                "currency": ("advertised $125", "advertised EUR 125"),
                "eligibility": ("Funding, eligibility and actual competition remain unverified.",
                                "Eligibility confirmed."),
                "role": ("(MEMBER [", "(OWNER ["),
                "reason": ("assigned review", "payment approved"),
            }[change]
            result.answer = result.answer.replace(before, after)
        return result
    monkeypatch.setattr(BountyProvider, "search", corrupted)
    assert asyncio.run(bench.measure())["mismatches"], change


def test_m04_foreign_v1(tmp_path):
    path = tmp_path / "foreign.db"
    db = sqlite3.connect(path)
    with db:
        for table in ("cache", "quota", "lease", "history"):
            db.execute(f"CREATE TABLE {table}(unrelated TEXT)")
        db.execute("INSERT INTO cache VALUES('sentinel')")
        db.execute("PRAGMA user_version=1")
    db.close()
    before = path.read_bytes()
    with pytest.raises(sqlite3.DatabaseError):
        with Store(path).transaction():
            pass
    assert path.read_bytes() == before


def test_m05_no_bulk_deserialization(tmp_path, monkeypatch):
    store = Store(tmp_path / "test.db")
    store.put("unrelated", time.time(), {"unneeded": True})
    original = json.loads
    def check(raw, *args, **kwargs):
        assert 'unneeded' not in str(raw)
        return original(raw, *args, **kwargs)
    monkeypatch.setattr(json, "loads", check)
    assert scan(tmp_path, Fake(items=[issue()])).matches


def test_m06_bounded_stream(tmp_path):
    chunks = []
    class Large(httpx.AsyncByteStream):
        async def __aiter__(self):
            for i in range(12):
                chunks.append(i)
                yield b"x" * 1_000_000
    with pytest.raises(ValueError):
        scan(tmp_path, lambda request: httpx.Response(200, stream=Large()))
    assert len(chunks) < 12


@pytest.mark.parametrize("mode", ["timeout", "status", "malformed"])
def test_m07_late_failure(tmp_path, mode):
    fake = Fake(items=[issue(), issue(2)])
    def handler(request):
        if request.url.path.endswith("/2/timeline"):
            if mode == "timeout":
                raise httpx.ReadTimeout("offline")
            return httpx.Response(500 if mode == "status" else 200, json=[{}])
        return fake(request)
    result = scan(tmp_path, handler)
    assert len(result.matches) == result.pending == 1 and result.partial


@pytest.mark.parametrize("overrides", [
    {"assignees": [{}]}, {"labels": [{"name": "Rust"}]},
    {"body": "Bounty withdrawn. BOUNTIES.md"}, {"body": "BOUNTIES.md - already claimed"},
    {"body": "Unpaid BOUNTIES.md"}, {"body": "BOUNTIES.md\nLanguage: TypeScript"},
])
def test_m08_unsafe_board_match(tmp_path, overrides):
    row = issue(**(dict(title="[bounty] patch", body="BOUNTIES.md") | overrides))
    fake = Fake(items=[row])
    raw = b"## Currently open\n### \x60[bounty] patch\x60 - $130"
    def handler(request):
        if request.url.path.endswith("BOUNTIES.md"):
            return httpx.Response(200, json=dict(type="file", path="BOUNTIES.md", encoding="base64",
                size=len(raw), content=base64.b64encode(raw).decode(),
                html_url="https://github.com/acme/lib1/blob/main/BOUNTIES.md"))
        return fake(request)
    assert not scan(tmp_path, handler, diversify=True).board


def test_l01_diagnostics_default(monkeypatch, tmp_path):
    monkeypatch.delenv("BOUNTYSENSE_DIAGNOSTICS", raising=False)
    monkeypatch.setattr(miner, "provider", BountyProvider(GitHub(store=Store(tmp_path / "diag.db"))))
    assert call(path="/diagnostics").status_code == 404


def test_l02_lost_lease(tmp_path):
    store = Store(tmp_path / "state.db")
    with store.scan():
        with store.transaction() as db:
            db.execute("UPDATE lease SET owner='another'")
        with pytest.raises(Busy):
            store.put("stale", time.time(), {})


def test_l03_untrusted_bump(tmp_path):
    now = datetime.now(timezone.utc).isoformat()
    row = issue(comments=1, created_at="2020-01-01T00:00:00Z", updated_at=now)
    bump = dict(comment(row, "bump"), created_at=now, author_association="NONE")
    result = scan(tmp_path, Fake(items=[row], events=[bump]))
    assert result.matches[0]["breakdown"]["freshness"] == 0


def test_l04_env_variants():
    def ignored(name):
        return subprocess.run(["git", "check-ignore", "--no-index", "-q", name],
                              cwd=Path(__file__).parents[2]).returncode == 0
    assert ignored(".env.local") and ignored("backend/.env.production")
    assert not ignored(".env.example")


def test_l05_sanitize_benchmark(monkeypatch, capsys):
    async def fake(self, plan):
        return SearchAnswer(answer="private-marker", sources=["https://example.invalid/private-marker"],
                            brief="Test.")
    monkeypatch.setattr(bench.PublicSearch, "search", fake)
    asyncio.run(bench.measure(live=True))
    assert "private-marker" not in capsys.readouterr().out


@pytest.mark.parametrize("version", [0, 2])
def test_m04_unknown_schema(tmp_path, version):
    path = tmp_path / "unknown.db"
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE unrelated(x TEXT)")
    db.execute(f"PRAGMA user_version={version}")
    db.close()
    before = path.read_bytes()
    with pytest.raises(sqlite3.DatabaseError):
        with Store(path).transaction():
            pass
    assert path.read_bytes() == before


def test_m07_search_stream_failure(tmp_path):
    fake = Fake(items=[issue()])
    def handler(request):
        if "in:title" in request.url.params.get("q", ""):
            return httpx.Response(200, json={"items": False})
        return fake(request)
    result = scan(tmp_path, handler)
    assert result.partial and result.matches


def test_l02_renewal(tmp_path, monkeypatch):
    store = Store(tmp_path / "test.db")
    now = [100]
    monkeypatch.setattr(time, "time", lambda: now[0])
    with store.scan():
        now[0] += 40
        store.put("checkpoint", now[0], {})
        now[0] += 20
        with pytest.raises(Busy):
            with Store(store.path).scan():
                pass


def test_m03_currency_suffix(monkeypatch):
    original = BountyProvider.search
    async def corrupted(self, query):
        r = await original(self, query)
        r.answer = r.answer.replace("advertised $125 ", "advertised $125 CAD ")
        return r
    monkeypatch.setattr(BountyProvider, "search", corrupted)
    assert asyncio.run(bench.measure())["mismatches"]


def test_h01_comment_closeout(tmp_path):
    row = issue(comments=1)
    event = comment(row, "We have paid the contributor.")
    assert not scan(tmp_path, Fake(items=[row], events=[event])).matches


def test_m06_legacy_stream(tmp_path, monkeypatch):
    import requests
    from backend.app.integrations.github.quota import BudgetSession
    monkeypatch.setenv("BOUNTYSENSE_DB", str(tmp_path / "budget.db"))
    def send(self, request, **kwargs):
        response = requests.Response()
        response.status_code = 200
        response._content = b"x" * 9_000_000
        response._content_consumed = True
        return response
    monkeypatch.setattr(requests.Session, "send", send)
    with BudgetSession() as session, pytest.raises(ValueError):
        session.trust_env = False
        session.get("https://api.github.com/search/issues")


def test_benchmark_language_is_exact():
    r = bench.mock(httpx.Request("GET", "https://api.github.com/search/issues",
                                 params={"q": "is:issue language:javascript"}))
    assert {i["id"] for i in r.json()["items"]} == {2, 9}


@pytest.mark.parametrize("body", [
    "Bounty $150\nCompensation is in platform credits only.",
    "Bounty $150 has already been paid.",
    "Bounty $150, payment depends on securing a sponsor.",
    "Bounty $150 is no longer open.",
    "Bounty $150 if the grant comes through.",
    "Bounty $150\nPayout completed.",
    "Bounty $150 already awarded.",
    "Bounty $150 is NOT payable.",
])
def test_nonoffers(tmp_path, body):
    assert not scan(tmp_path, Fake(items=[issue(body=body)])).matches


@pytest.mark.parametrize("body", [
    "You will be paid $150 for this bounty after merge.",
    "Bounty $150. This bounty has not been claimed.",
    "Bounty $150, payable in USD on acceptance.",
    "Bounty $150 for implementing API tokens.",
])
def test_cash_offers(tmp_path, body):
    assert scan(tmp_path, Fake(items=[issue(body=body)])).matches


def test_claim_comment_excludes_board(tmp_path):
    row = issue(title="[bounty] repair", body="BOUNTIES.md", comments=1)
    claim = dict(comment(row, "I claim this bounty."), author_association="NONE")
    sample = scan(tmp_path, Fake(items=[row], events=[claim]))
    from backend.app.integrations.github.boards import reviewable
    from backend.app.integrations.github.offers import audit
    assert not sample.matches
    assert not reviewable(row, audit(row, [claim], True, 0, 100000), parse("Python bounties"))


def test_lease_expired_without_successor(tmp_path, monkeypatch):
    store = Store(tmp_path / "isolated.db")
    now = [100]
    monkeypatch.setattr(time, "time", lambda: now[0])
    with store.scan():
        now[0] += 60
        with pytest.raises(Busy):
            store.put("stale", now[0], [])


def test_legacy_opt_in_preserves_quota(tmp_path):
    from backend.app.integrations.github.storage import LEGACY, schema
    path = tmp_path / "legacy.db"
    db = sqlite3.connect(path)
    with db:
        for sql in schema(LEGACY).values():
            db.execute(sql)
        db.execute("INSERT INTO quota VALUES('core','{}')")
        db.execute("PRAGMA user_version=2")
    db.close()
    before = path.read_bytes()
    with pytest.raises(sqlite3.DatabaseError):
        Store(path).load(60)
    assert path.read_bytes() == before
    with Store(path, adopt=True).transaction() as db:
        assert db.execute("SELECT * FROM quota").fetchall() == [("core", "{}")]


def test_h02_revision_survives_cache_pruning(tmp_path):
    fake = Fake(items=[issue(body="Bounty withdrawn", updated_at="2027-01-05T12:00:00Z")])
    assert not scan(tmp_path, fake).matches
    with Store(tmp_path / "test.db").transaction() as db:
        db.execute("UPDATE cache SET at=0")
    fake.items = [issue()]
    assert not scan(tmp_path, fake).matches
    fake.items = [issue(updated_at="2027-01-06T12:00:00Z")]
    assert scan(tmp_path, fake).matches


def test_review_deadline_keeps_first_lead(tmp_path, monkeypatch):
    from backend.app.integrations.github import miner as gh
    now = [0]
    monkeypatch.setattr(gh, "scan_clock", lambda: now[0])
    fake = Fake(items=[issue(), issue(2)])
    async def handler(request):
        if request.url.path.endswith("/1/timeline"):
            now[0] += gh.SCAN_BUDGET + 1
        return fake(request)
    result = scan(tmp_path, handler)
    assert result.partial and len(result.matches) == result.pending == 1


def test_board_task_tag_in_body(tmp_path):
    row = issue(title="[bounty] repair", body="BOUNTIES.md\n[Rust] CLI fix")
    fake = Fake(items=[row])
    result = scan(tmp_path, fake)
    assert result.rejected["task_language_mismatch"] == 1


def test_untrusted_claim_question_with_greeting(tmp_path):
    row = issue(comments=1)
    event = dict(comment(row, "Hello, is this bounty claimed?"), author_association="NONE")
    assert scan(tmp_path, Fake(items=[row], events=[event])).matches


def test_untrusted_statement_held(tmp_path):
    row = issue(comments=1)
    event = dict(comment(row, "The bounty was claimed."), author_association="NONE")
    sample = scan(tmp_path, Fake(items=[row], events=[event]))
    assert not sample.matches and sample.rejected["unconfirmed_closeout"] == 1


def test_maintainer_deadline(tmp_path):
    row = issue(comments=1)
    event = comment(row, "The reward has been withdrawn.")
    assert not scan(tmp_path, Fake(items=[row], events=[event])).matches


def test_quota_new_reset_window(monkeypatch):
    now = [1000]
    monkeypatch.setattr(time, "time", lambda: now[0])
    budget = Budget()
    budget.observe("core", limit(1, 1100))
    budget.reserve("core")
    now[0] = 1102
    budget.observe("core", limit(55, 1500))
    budget.observe("core", limit(0, 1100))
    assert budget.status()["core"] == dict(wait=0, remaining=55, reset=1500)


def test_forged_schema_with_app_id(tmp_path):
    path = tmp_path / "test.db"
    with Store(path).transaction() as db:
        db.execute("ALTER TABLE history ADD COLUMN extra TEXT")
        db.execute("PRAGMA user_version=1")
    previous = path.read_bytes()
    with pytest.raises(sqlite3.DatabaseError):
        Store(path).load(10)
    assert path.read_bytes() == previous


def test_remote_diagnostics_opt_in(monkeypatch):
    monkeypatch.setenv("BOUNTYSENSE_DIAGNOSTICS", "1")
    async def send():
        transport = httpx.ASGITransport(app=miner.app, client=("192.0.2.50", 7777))
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.get("/diagnostics", headers={"X-Forwarded-For": "127.0.0.1"})
    assert asyncio.run(send()).status_code == 404


@pytest.mark.parametrize("detail", ["Status: assigned", "Language: Rust", "Reward withdrawn",
                                    "Payment in credits", "Amount: $700"])
def test_board_section_conflicts(detail):
    from backend.app.integrations.github import boards
    row = issue(title="[bounty] repair", body="BOUNTIES.md")
    raw = ("## Currently open\n### \x60[bounty] repair\x60 - $125\n" + detail).encode()
    data = dict(type="file", path="BOUNTIES.md", encoding="base64", size=len(raw),
                content=base64.b64encode(raw).decode(),
                html_url="https://github.com/acme/lib1/blob/main/BOUNTIES.md")
    listings = boards.listings(data, "acme/lib1")
    assert not list(boards.evidence("acme/lib1", [row], listings, parse("Python bounties")))


def test_schema_rejects_foreign_app_id_even_with_opt_in(tmp_path):
    store = Store(tmp_path / "foreign.db", adopt=True)
    with store.transaction() as db:
        db.execute("PRAGMA application_id=44")
    before = store.path.read_bytes()
    with pytest.raises(sqlite3.DatabaseError):
        store.load(60)
    assert store.path.read_bytes() == before


def test_duplicate_timeline_never_completes_short(tmp_path):
    row = issue(comments=2)
    fake = Fake(items=[row], events=[comment(row, "Working")], more=True)
    assert scan(tmp_path, fake).partial
    fake.more = False
    result = scan(tmp_path, fake)
    assert result.partial and not result.complete and not result.matches


def test_local_diagnostics_opt_in(tmp_path, monkeypatch):
    monkeypatch.setenv("BOUNTYSENSE_DIAGNOSTICS", "1")
    monkeypatch.setattr(miner, "provider", BountyProvider(GitHub(store=Store(tmp_path / "diag.db"))))
    assert "quotas" in call(path="/diagnostics").json()["github"]


def test_h02_stale_comment_after_expiry(tmp_path):
    row = issue(comments=1)
    fake = Fake(items=[row], events=[comment(row, "Reward withdrawn")])
    assert not scan(tmp_path, fake).matches
    with Store(tmp_path / "test.db").transaction() as db:
        db.execute("UPDATE cache SET at=0")
    fake.events = [comment(row, "Still open")]
    assert not scan(tmp_path, fake).matches


def test_m07_malformed_later_label(tmp_path):
    def handler(request):
        bad = "in:title" in request.url.params.get("q", "")
        return Fake(items=[issue(2, labels=[{}])] if bad else [issue()])(request)
    result = scan(tmp_path, handler)
    assert result.partial and len(result.matches) == 1


def test_m07_bad_comment_date(tmp_path):
    second = issue(2, comments=1)
    fake = Fake(items=[issue(), second])
    def handler(request):
        if request.url.path.endswith("/2/timeline"):
            return httpx.Response(200, json=[dict(comment(second, "Bounty $150"), created_at="invalid")])
        return fake(request)
    result = scan(tmp_path, handler)
    assert result.partial and len(result.matches) == 1


def test_h03_large_checkpoint(tmp_path):
    row = issue(comments=2)
    fake = Fake(items=[row], events=[comment(row, "x " * 1750000)], more=True)
    assert scan(tmp_path, fake).partial
    fake.events = [dict(comment(row, "y " * 300000), id=43)]
    assert scan(tmp_path, fake).partial
    fake.more, fake.events = False, []
    assert scan(tmp_path, fake).complete == 1
    assert fake.pages == ["1", "2", "3"]
