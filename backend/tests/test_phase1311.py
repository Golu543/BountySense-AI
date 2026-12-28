"""Phase 13.1.1 independent synthetic regression cases. No GitHub traffic."""
import asyncio

import httpx
import pytest

from backend.app.integrations.github.miner import GitHub
from backend.app.integrations.github.storage import Busy, Store
from backend.app.services.opportunities import Profile, task_hits
from backend.tests.test_miner import issue
from backend.tests.test_phase101 import fake, miner, note, scan


RATES = [
    "100 USD/hour", "100 USD / hour", "100 USD/week", "100 USD annually",
    "$100 / DAY", "USD 100 /wk", "100 usd / yr.", "US$100 per month",
    "$100 (weekly)", "$100, recurring", "$100 every two weeks",
    "$100 per user", "$100 a year", "$100 billed quarterly", "$100/HR",
    "$100 per 1,000 requests", "100 USD - paid daily", "100 USD per-hour",
    "$100 biweekly", "$100 p.a.", "$100 per milestone", "$100 per day",
]
BENEFITS = [
    "100 USD discount", "100 USD worth of tokens", "$100 subscription credits",
    "$100 coupon", "$100 in gift cards", "$100 gift-card", "$100 promotional benefits",
    "100 USD equivalent in merchandise", "$100 store credit", "$100 paid in BTC",
    "$100 in ETH", "$100, payable in USDC", "100 USD off", "$100 voucher",
    "$100 plus tokens", "$100 + merchandise", "$100 paid as a promo code",
    "$100 as a free subscription", "$100 in cloud credits", "$100 in product vouchers",
]


@pytest.mark.parametrize("amount", RATES)
def test_h01_rate(amount):
    check_hold(amount)


@pytest.mark.parametrize("amount", BENEFITS)
def test_h02_benefits(amount):
    check_hold(amount)


def check_hold(amount):
    fields = dict(title="Python bounty " + amount, body="")
    data = scan(fake(**fields))
    reply = miner(fake(**fields))
    assert not data["opportunities"] and not reply.brief.startswith("Found"), reply.brief
    row, = data["held"]
    assert "100" in row["advertised_amounts"] and row["url"] in row["evidence_sources"]
    assert row["reward"] is None and row["payment"] == "unverified"


@pytest.mark.parametrize("task", [
    "fixing subscription settings", "equivalent output", "implementing hourly reports",
    "adding a discount calculator", "a weekly chart", "fixing token parsing",
    "the monthly billing screen", "the coupon form", "implementing a recurring reminder",
])
def test_m03_fixed_task(task):
    fields = dict(title="Python bounty $100 for " + task, body="")
    row, = scan(fake(**fields))["opportunities"]
    assert row["reward"] == "100" and row["reward_source"] == issue()["html_url"]
    reply = miner(fake(**fields))
    assert reply.brief.startswith("Found") and reply.sources == [row["url"]]


@pytest.mark.parametrize("body", [
    "Module: src/example.py.md", "Target file: a.py.bak",
    "Module: src/example.py (do not modify)", "Module: legacy.py (historical reference)",
    "Module: src/app.py (read only)", "Module: old.py, leave unchanged",
    "Module: historical.py (for context only)", "Module: x.py (do not edit)",
    "Target file: a.py (obsolete)", "Module: src/a.py; do not change this file",
])
def test_m01_path(body):
    assert not task_hits(body, ["python"])


@pytest.mark.parametrize("text,expected", [
    ("The project uses TypeScript. Implement Python support.", ["python"]),
    ("Environment: Python 3.10. Implement the fix in React.", ["react"]),
    ("Tested with Node.js 22; fix Python and React support", ["python", "react"]),
    ("Related links: https://example.org/python. Implement TypeScript support.", ["typescript"]),
    ("Fix React component; Python used only for CI", ["react"]),
    ("Environment: Python 3.10, implement React rendering", ["react"]),
    ("Module: `src/app.py`. Implement React support.", ["python", "react"]),
    ("Target file: src/foo.bar.tsx", ["typescript"]),
    ("Environment: e.g. Python 3.12. Add Node.js tests.", ["node.js"]),
])
def test_m02_context(text, expected):
    assert task_hits(text, ["python", "react", "typescript", "node.js"]) == expected


class Timeline:
    def __init__(self):
        self.pages = []
        self.events = []
        self.status = 200
        self.more = False

    def __call__(self, request):
        page = int(request.url.params["page"])
        if request.url.path == "/search/issues":
            return httpx.Response(200, json=dict(items=[issue(page, title="Python parser", comments=1)],
                                  total_count=60, incomplete_results=False))
        self.pages.append((request.url.path, page))
        headers = {"link": '<https://api.github.com/next>; rel="next"'} if self.more else {}
        return httpx.Response(self.status, json=self.events, headers=headers)


def test_m04_restart_and_recovery(tmp_path):
    upstream = Timeline()
    path = tmp_path / "recovery.db"
    first = scan(upstream, db=path, checks=1)
    assert first["coverage"]["next_page"] is None
    assert first["coverage"]["retryable"] == 1 and not first["opportunities"]
    upstream.events = [note(1, "Confirmed")]
    recovered = scan(upstream, db=path, checks=1)
    assert recovered["coverage"]["page"] == 1 and recovered["coverage"]["next_page"] == 2
    assert recovered["opportunities"][0]["coverage_complete"]
    assert len(upstream.pages) == 2 and upstream.pages[0] == upstream.pages[1]


def test_m04_exhaustion(tmp_path):
    upstream = Timeline()
    path = tmp_path / "terminal.db"
    for attempt in range(3):
        data = scan(upstream, db=path, checks=1)
        c = data["coverage"]
        assert not data["opportunities"] and not c["page_review_complete"]
        assert c["page"] == 1 and c["next_page"] == (2 if attempt == 2 else None)
    assert c["terminal_incomplete"] == 1 and not c["retryable"]
    assert data["held"][0]["recovery"] == "exhausted"
    for _ in range(5):
        data = scan(upstream, db=path, checks=1)
        assert data["coverage"]["page"] == 2 and not data["opportunities"]
    assert len(upstream.pages) == 6


def test_m04_same_revision_lease(tmp_path):
    upstream = Timeline()
    path = tmp_path / "race.db"
    scan(upstream, db=path)
    with Store(path).scan(), pytest.raises(Busy):
        scan(upstream, db=path)
    assert len(upstream.pages) == 1


def test_m04_throttling(tmp_path):
    upstream = Timeline()
    path = tmp_path / "quota.db"
    scan(upstream, db=path)
    upstream.status = 429
    limited = scan(upstream, db=path)["coverage"]
    assert limited["limited"] and limited["page"] == 1 and limited["next_page"] is None
    assert len(upstream.pages) == 2


def test_m04_memory_concurrency():
    async def run():
        upstream = Timeline()
        async def delayed(request):
            await asyncio.sleep(0)
            return upstream(request)
        g = GitHub(httpx.MockTransport(delayed))
        p = Profile(skills=["python"])
        results = await asyncio.gather(g.search(p), g.search(p), return_exceptions=True)
        assert sum(isinstance(r, Busy) for r in results) == 1
        assert len(upstream.pages) == 1
    asyncio.run(run())

@pytest.mark.parametrize("amount", [
    "100 USD for patch, paid every 2 weeks", "$100 for fixing CSS, plus a coupon",
    "100 USD worth of merch", "100 USD paid as merch", "100 USD/PR",
    "100 USD per pull request", "100 USD a month", "$100 every 2 days",
    "USD 100 every Friday", "USD 100 p/h", "$100 recurrent", "$100 x 5 days",
    "$100 for every submission", "$100 for 25 store tokens", "$100 paid every fortnight",
    "$100 for fixing CSS (paid weekly)", "$100 cash plus a coupon",
    "$100 for implementing features, paid as tokens", "$100 per calendar day",
])
def test_additional_terms(amount):
    check_hold(amount)


@pytest.mark.parametrize("description", [
    "fixing the hourly rate UI", "fixing coupon and discount logic",
    "fixing gift card validation", "adding a credits counter", "implementing a crypto price widget",
])
def test_technical_object_is_not_payment(description):
    title = "Python bounty $100 for " + description
    assert scan(fake(title=title, body=""))["opportunities"]


@pytest.mark.parametrize("text", [
    "Module: a.py (reference only)", "Module: old.py\nDo not edit old.py.",
    "Historical reference: Python parser", "Module: a.py.bak", "Module: src/x.py (do not edit)",
])
def test_module_exclusions_both_paths(text):
    fields = dict(title="Parser", body=text + "\nBounty $100")
    assert not scan(fake(**fields))["opportunities"]
    assert not miner(fake(**fields)).brief.startswith("Found")


@pytest.mark.parametrize("terms", ["Paid every Monday", "Payment: token equivalent",
                                   "Payment: merchandise", "Compensation: coupon"])
def test_follow_up_terms(terms):
    event = note(1, terms)
    assert not scan(fake(event))["opportunities"]
    assert not miner(fake(event)).brief.startswith("Found")


def test_independent_clauses():
    assert task_hits("The project uses Python, but implement in TypeScript.",
                     ["python", "typescript"]) == ["typescript"]
    assert task_hits("Module: src/logic.py and implement React screens.",
                     ["python", "react"]) == ["python", "react"]


def test_replay_cannot_drop_pr(tmp_path):
    path = tmp_path / "retain.db"
    up = Timeline()
    up.events = [dict(event="cross-referenced", source=dict(issue=dict(
        html_url="https://github.com/acme/lib1/pull/4", state="open")))]
    assert not scan(up, db=path)["opportunities"]
    up.events = [note(1, "Thanks")]
    for _ in range(2):
        result = scan(up, db=path)
        assert not result["opportunities"]
    assert result["coverage"]["terminal_incomplete"] == 1


def test_replay_across_multiple_pages(tmp_path):
    path = tmp_path / "restart.db"
    up = Timeline()
    for more in [True, False, True]:
        up.more = more
        assert scan(up, db=path)["coverage"]["next_page"] is None
    up.more = False
    up.events = [note(1, "Confirmed")]
    result = scan(up, db=path)
    assert [page for _, page in up.pages] == [1, 2, 1, 2]
    assert result["opportunities"][0]["coverage_complete"]


def test_page_loop_guard(tmp_path, monkeypatch):
    monkeypatch.setattr("backend.app.integrations.github.miner.MAX_TIMELINE_PAGES", 3)
    up = Timeline()
    up.more = True
    for _ in range(3):
        result = scan(up, db=tmp_path / "loop.db")
        assert not result["opportunities"]
    assert result["held"][0]["recovery"] == "page_limit"
    assert result["coverage"]["next_page"] == 2
