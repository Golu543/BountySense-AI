"""Independent audit regressions. Public GitHub is simulated throughout."""
import asyncio
from copy import deepcopy
from pathlib import Path
import time

import httpx
import pytest

from backend.app.integrations.github.miner import GitHub
from backend.app.integrations.github.storage import Store
from backend.app.services.opportunities import Profile, report
from backend.app.services.telegraph import BountyProvider
from backend.tests.test_miner import Fake, issue
from scripts import phase10_benchmark as bench

PY = Profile(skills=["python"])


def note(n, text, who="owner", role="OWNER", kind="User"):
    return dict(event="commented", id=n, body=text, author_association=role,
                html_url=issue()["html_url"] + f"#issuecomment-{n}",
                user=dict(login=who, type=kind))


def fake(*events, **overrides):
    fields = dict(title="Python task", comments=sum(e["event"] == "commented" for e in events))
    return Fake(items=[issue(**(fields | overrides))], events=list(events))


def scan(upstream, profile=PY, db=None, **options):
    gh = GitHub(httpx.MockTransport(upstream), store=Store(db) if db else None, **options)
    return report(asyncio.run(gh.search(profile)))


def miner(upstream):
    provider = BountyProvider(GitHub(httpx.MockTransport(upstream)))
    return asyncio.run(provider.search("Python bounties"))


@pytest.mark.parametrize("terms", ["NZD", "HKD", "CAD", "AUD", "BTC", "USDT", "SOL",
                                    "XYZ", "in Amazon gift cards", "in cloud credits"])
def test_h01_currency(terms):
    upstream = fake(body="Bounty $150 " + terms)
    assert not scan(upstream)["opportunities"]
    assert miner(upstream).brief.startswith("No qualifying")


@pytest.mark.parametrize("body", ["Bounty USD 150", "Bounty 150 USD", "Bounty US$150",
                                  "Bounty $150 on acceptance", "You will be paid $150 after merge"])
def test_h01_positive(body):
    entry, = scan(fake(body=body))["opportunities"]
    assert (entry["reward"], entry["currency"], entry["reward_source"]) == ("150", "USD", issue()["html_url"])


@pytest.mark.parametrize("text,status", [
    ("Bounty $150 was awarded yesterday", "already_paid"),
    ("We have sent the $150 bounty to the previous contributor.", "already_paid"),
    ("Bounty $150 in cash if we raise enough money", "conditional_reward"),
    ("Bounty $150 if we can secure funds", "conditional_reward"),
    ("Bounty $150 might be paid later", "conditional_reward"),
])
def test_h02_history(text, status):
    upstream = fake(body=text)
    row, = scan(upstream)["held"]
    assert row["availability"] == status
    assert miner(upstream).brief.startswith("No qualifying")


def claim(n, who):
    return note(n, "/claim", who, "NONE")


@pytest.mark.parametrize("text", ["Claim expired", "Claim released @a? No, it remains active",
                                   "Claim not released @a", "> /unclaim", "Claim released @a and @b?"])
def test_h03_ambiguous(text):
    row, = scan(fake(claim(1, "a"), claim(2, "b"), note(3, text)))["held"]
    assert row["competition"]["active_claims"] == 2


def test_h03_targeted_and_renewed():
    events = [claim(1, "a"), claim(2, "b"), note(3, "Claim released @a. @b remains active")]
    row, = scan(fake(*events))["held"]
    assert row["competition"]["active_claims"] == 1
    assert scan(fake(*events, claim(4, "a")))["held"][0]["competition"]["active_claims"] == 2


def test_shared_claim():
    upstream = fake(claim(1, "a"))
    assert not scan(upstream)["opportunities"]
    answer = miner(upstream)
    assert answer.brief.startswith("No qualifying") and " advertised " not in answer.answer


def test_h04_conflict_survives_restarts(tmp_path):
    db = tmp_path / "audit.db"
    for msg, expected in [("hello", True), ("Bounty withdrawn", False), ("hello", False)]:
        assert bool(scan(fake(note(1, msg)), db=db)["opportunities"]) == expected
        with Store(db).transaction() as cx:
            cx.execute("UPDATE cache SET at=0")
    assert scan(fake(note(1, "Reinstated bounty $150"), updated_at="2027-01-01T00:00:00Z"),
                db=db)["opportunities"]


@pytest.mark.parametrize("overrides", [
    {"body": "Bounty $150 only for US citizens"}, {"body": "Bounty $150. This task is assigned"},
    {"labels": [{"name": "assigned"}]}, {"labels": [{"name": "claimed"}]},
    {"labels": [{"name": "internal only"}]},
])
def test_h05_restrictions(overrides):
    upstream = fake(**overrides)
    assert not scan(upstream)["opportunities"]
    assert miner(upstream).brief.startswith("No qualifying")


@pytest.mark.parametrize("upstream", [
    fake(note(1, "hello"), comments=0),
    fake(dict(event="cross-referenced", source=dict(issue=dict(pull_request={}, state="open")))),
    fake(dict(event="cross-referenced", source=dict(issue=dict(html_url="https://github.com/x/y/pull/1")))),
])
def test_h06_coverage(upstream):
    result = scan(upstream)
    assert not result["opportunities"] and not result["coverage"]["complete"]
    assert result["coverage"]["verified"] == 0
    assert miner(upstream).brief.startswith("No qualifying")


@pytest.mark.parametrize("language,skill", [
    ("Python", "fastapi"), ("Python", "flask"), ("Python", "django"), ("Python", "pytest"),
    ("JavaScript", "react"), ("TypeScript", "react"), ("JavaScript", "node.js"), ("C++", "cmake"),
])
def test_m01_compatible(language, skill):
    result = scan(fake(title=f"Fix {skill}", body=f"Language: {language}\nBounty $150"),
                  Profile(skills=[skill]))
    assert result["opportunities"][0]["matched_skills"] == [skill]


def test_m02_negated_skills():
    assert not scan(fake(title="Rust parser", body="Bounty $150\nNo Python or FastAPI required."))["opportunities"]
    assert not scan(fake(title="Rust parser", body="Bounty $150\nDo not use Python."))["opportunities"]


@pytest.mark.parametrize("kind", ["User", "Bot"])
def test_m03_untrusted_amount(kind):
    upstream = fake(note(1, "I propose a bounty of $900", "visitor", "NONE", kind))
    entry, = scan(upstream)["opportunities"]
    assert entry["reward"] == "150" and entry["reward_source"] == issue()["html_url"]


@pytest.mark.parametrize("events", [
    [note(1, "Assigned to @a"), dict(event="unassigned", id=2)],
    [claim(1, "a"), note(2, "The claim expired yesterday")],
    [note(1, "Bounty withdrawn"), note(2, "Reinstated bounty $150")],
])
def test_m04_ordering(events):
    assert scan(fake(*events))["opportunities"]


def test_m05_reversible_pagination(tmp_path):
    db = tmp_path / "pages.db"
    upstream = fake(note(1, "Bounty claimed by @xyz"), comments=2)
    upstream.more = True
    assert not scan(upstream, db=db)["opportunities"]
    upstream.events, upstream.more = [note(2, "Claim released @xyz")], False
    assert scan(upstream, db=db)["opportunities"]
    assert upstream.pages == ["1", "2"]


def test_m06_expiry(tmp_path, monkeypatch):
    now = [time.time()]
    monkeypatch.setattr(time, "time", lambda: now[0])
    db = tmp_path / "ttl.db"
    upstream = fake(note(1, "Hello"), comments=2)
    upstream.more = True
    scan(upstream, db=db, ttl=2)
    upstream.events, upstream.more = [note(2, "Again")], False
    def slow(request):
        if request.url.path.endswith("/timeline"):
            now[0] += 3
        return upstream(request)
    data = scan(slow, db=db, ttl=2)
    assert not data["opportunities"] and not data["coverage"]["complete"]


def test_m07_context():
    assert scan(fake(title="Python fix expired session handling"))["opportunities"]
    assert scan(fake(note(1, "> I am interested")), Profile(skills=["python"], competition="low"))["opportunities"]
    assert scan(fake(note(1, "I submitted my proposal yesterday")))["held"][0]["availability"] == "proposal_pending"


@pytest.mark.parametrize("section,key,value", [
    ("opportunities", "priority_score", 999), ("opportunities", "eligibility_restrictions", "detected"),
    ("opportunities", "coverage_complete", False), ("held", "reason", None),
    ("opportunities", "reward", "1"), ("opportunities", "currency", "NZD"),
    ("opportunities", "reward_source", "invented"), ("opportunities", "last_verified_at", "2000-01-01"),
])
def test_m08_mutations(section, key, value):
    data = scan(bench.replay, checks=10)
    bench.check(data)
    changed = deepcopy(data)
    changed[section][0][key] = value
    with pytest.raises(AssertionError):
        bench.check(changed)


def test_l01_no_constant_availability_bonus():
    assert "availability" not in scan(fake())["opportunities"][0]["breakdown"]


def test_l02_funnel():
    data = scan(Fake(items=[issue(1, title="Python"), issue(2, title="Python"),
                            issue(3, title="Rust")]), checks=1)["coverage"]
    assert data["funnel"] == dict(filtered=1, pending=1, incomplete=0, verified_held=0, ranked=1)
    assert sum(data["funnel"].values()) == data["discovered"]


def test_l03_whitespace():
    assert not Path(__file__).with_name("test_phase10.py").read_text().endswith("\n\n")


def test_recovery_fairness(tmp_path):
    upstream = Fake(items=[issue(1, title="Python"), issue(2, title="Python")])
    def serve(req):
        upstream.more = "/issues/1/" in req.url.path
        return upstream(req)
    db = tmp_path / "fair.db"
    scan(serve, checks=1, db=db)
    assert scan(serve, checks=1, db=db)["opportunities"][0]["url"].endswith("/2")
    assert upstream.pages == ["1", "1"]


def test_benchmark_detects_claim_release_withdrawal_and_order():
    assert asyncio.run(bench.run()) >= 10


@pytest.mark.parametrize("statement", [
    "Bounty $150 (NZD)", "Bounty $150 in USDC", "Bounty $150 in store credit",
    "Bounty $150 was already disbursed", "Bounty $150 in bitcoin", "Bounty $150 in crypto",
    "Bounty $150 in nzd", "Bounty $150 in HK dollars", "Bounty $150 in xmr",
    "Bounty $150 has been sent to @dev", "Bounty $150 not available",
])
def test_extended_payment_holds(statement):
    assert not scan(fake(body=statement))["opportunities"]


def test_released_claim_cannot_reverse_withdrawal():
    upstream = fake(note(1, "Bounty withdrawn"), note(2, "Claim released @abc"))
    assert not scan(upstream)["opportunities"]
    assert miner(upstream).brief.startswith("No qualifying")


def test_quoted_withdrawal_and_repeat_terms():
    upstream = fake(note(1, '> Bounty withdrawn'), title="Python Python Python")
    control = fake(note(1, "Hello"))
    assert scan(upstream)["opportunities"][0]["breakdown"] == scan(control)["opportunities"][0]["breakdown"]


def test_bare_language_does_not_invent_framework():
    assert not scan(fake(), Profile(skills=["django"]))["opportunities"]


def test_renewal_after_paid_does_not_reopen():
    upstream = fake(note(1, "Bounty already paid"), note(2, "Reinstated bounty $150"))
    assert not scan(upstream)["opportunities"]


def test_label_mismatch_after_unassignment():
    upstream = fake(dict(event="unassigned", id=2), labels=[{"name": "assigned"}])
    assert not scan(upstream)["opportunities"]


def test_released_competition_has_no_stale_low_filter():
    upstream = fake(claim(1, "dev"), note(2, "/unclaim", "dev", "NONE"))
    assert scan(upstream, Profile(skills=["python"], competition="low"))["opportunities"]
    provider = BountyProvider(GitHub(httpx.MockTransport(upstream)))
    answer = asyncio.run(provider.search("Python opportunities with low competition"))
    assert " advertised " in answer.answer


@pytest.mark.parametrize("body", [
    "Bounty $150 in xyz", "Bounty $150 in reward points", "Bounty $150 in platform tokens",
    "Bounty $150 in litecoin", "Bounty $150 in British pounds", "Bounty $150 if sponsors agree",
    "Previously awarded bounty $150", "Historical bounty $150", "Bounty $150 was paid last year",
    "Bounty $150 was not awarded", "Bounty $150 no longer funded",
    "Bounty $150\nOnly residents of Canada may participate",
    "Bounty $150\nEligible participants must be US citizens",
    "Bounty $150\nApplicants must reside in the US",
    "Bounty $150\nOnly maintainers are eligible",
    "Bounty $150\nThe reward was transferred to @dev",
    "Bounty $150 subject to securing funds",
    "Bounty $150\nPayment will depend on raising money",
    "Bounty $150\nNo payout unless we secure funding",
    "Bounty $150 was sent yesterday", "Bounty $150\nPaid in full yesterday",
    "Bounty $150\nPayment is conditional on sponsorship",
    "Bounty $150\nThis reward has been awarded",
])
def test_review_unsafe_terms(body):
    assert not scan(fake(body=body))["opportunities"]


def test_never_release_another_assignee():
    events = [note(1, "Assigned to @a"), dict(event="unassigned", id=2, assignee={"login": "b"})]
    assert not scan(fake(*events))["opportunities"]


def test_untrusted_and_quoted_release():
    for msg in [note(2, "Claim released @a", "stranger", "NONE"), note(2, "> Claim released @a"),
                note(2, "Claim released @a", kind="Bot"), note(2, "Claim released @a. No, still active.")]:
        assert not scan(fake(claim(1, "a"), msg))["opportunities"]


def test_fenced_claim_examples_are_not_activity():
    assert scan(fake(note(1, "```\n/claim\n```")))["opportunities"]


def test_conflict_restart_funnel_and_expiry(tmp_path):
    db = tmp_path / "review.db"
    for msg in ("hello", "Bounty withdrawn", "hello"):
        data = scan(fake(note(1, msg)), db=db)
        coverage = data["coverage"]
        assert sum(coverage["funnel"].values()) == coverage["discovered"]
        with Store(db).transaction() as cx:
            cx.execute("UPDATE cache SET at=0")
    assert not data["opportunities"]
    assert coverage["funnel"]["incomplete"] == 1


def test_fairness_after_upstream_failure(tmp_path):
    db = tmp_path / "turn.db"
    upstream = Fake(items=[issue(1, title="Python"), issue(2, title="Python")])
    def handler(request):
        if "/issues/1/" in request.url.path:
            raise httpx.ReadTimeout("offline")
        return upstream(request)
    with pytest.raises(httpx.ReadTimeout):
        scan(handler, db=db, checks=1)
    assert scan(handler, db=db, checks=1)["opportunities"][0]["url"].endswith("/2")


@pytest.mark.parametrize("body", [
    "Bounty $150 paid on merge", "Reward $150 paid after acceptance",
    "Bounty $150 for fixing expired sessions", "Bounty $150 for removing expired API keys",
])
def test_prospective_cash(body):
    assert scan(fake(body=body))["opportunities"]


@pytest.mark.parametrize("body", [
    "Bounty $150 xyz", "Bounty $150 in tokens", "Bounty $150\nThis bounty is not a cash reward",
    "Bounty $150\nThis task has already been assigned", "Bounty $150\nThis bounty has been reserved",
    "Bounty $150\nPayment depends on whether a donor contributes",
])
def test_hold_unknown_unit_or_status(body):
    assert not scan(fake(body=body))["opportunities"]


def test_multi_claim_targeted_contradiction():
    data = scan(fake(claim(1, "alice"), note(2, "Claim released @alice. @alice still active.")))
    assert not data["opportunities"]


def test_release_only_clears_claim():
    data = scan(fake(claim(1, "alice"), note(2, "# Proposal", "alice", "NONE"),
                     note(3, "Claim expired @alice")))
    assert data["held"][0]["availability"] == "proposal_pending"


def test_interleaved_claims_release_and_renew():
    events = [claim(1, "a"), claim(2, "b"), note(3, "Claim expired @a"), claim(4, "a"),
              note(5, "/unclaim", "b", "NONE")]
    assert scan(fake(*events))["held"][0]["competition"]["active_claims"] == 1


def test_different_revision_requires_real_offer(tmp_path):
    db = tmp_path / "conflict.db"
    for msg in ["Hello", "Bounty withdrawn"]:
        scan(fake(note(1, msg)), db=db)
        with Store(db).transaction() as cx:
            cx.execute("UPDATE cache SET at=0")
    data = scan(fake(note(1, "Bounty $150", "visitor", "NONE"), body="",
                     updated_at="2027-01-02T00:00:00Z"), db=db)
    assert not data["opportunities"]
