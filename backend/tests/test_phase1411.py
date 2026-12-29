"""Captured fragments are kept separate from invented task and timeline controls."""
import pytest

from backend.tests.test_miner import Fake, issue
from backend.tests.test_phase101 import fake, miner, note, scan
from scripts.phase1411_benchmark import CASES, decision, retained, snow


@pytest.mark.parametrize("body,expected", CASES)
def test_pair(body, expected):
    assert decision(body, expected) == "correct"


def test_snow():
    source = Fake(items=[snow(1), snow(3)])
    answer = miner(source)
    assert not answer.brief.startswith("Found")
    assert "duplicate announcement (1)" in answer.answer
    assert not source.timelines


@pytest.mark.parametrize("n", [3, 5, 6])
def test_warp_partial(n):
    assert retained(n)


@pytest.mark.parametrize("text", [
    "Only the winning team gets paid.", "Ranked by community votes. Top submission wins.",
    "It's a grant contest. Judges decide.", "The prize is split among winners.",
])
def test_authoritative_conditions(text):
    assert not scan(fake(note(1, text)))["opportunities"]
    assert not miner(fake(note(1, text))).brief.startswith("Found")


def test_distinct_tasks_same_terms():
    source = Fake(items=[issue(i, title=f"Python {task}", body="Fixed bounty $660 after merge",
                               html_url=f"https://github.com/example/repo/issues/{i}")
                         for i, task in enumerate(["crop", "rotate"], 1)])
    assert len(scan(source)["opportunities"]) == 2


def test_report():
    source = fake(title="Generated bounty analysis", body="Python\nReward $500\nScore: 92/100")
    assert not scan(source)["opportunities"]
    assert not source.timelines


def test_maintainer_separate_task():
    def source():
        return fake(note(1, "Independent fixed bounty $250 for fixing this Python exporter."),
                    body="Hackathon grand prize $800", user={"login": "bot", "type": "Bot"},
                    author_association="NONE")
    row, = scan(source())["opportunities"]
    assert row["reward"] == "250" and row["reward_source"].endswith("#issuecomment-1")
    assert "advertised $250 " in miner(source()).answer


@pytest.mark.parametrize("condition", ["Payment in tokens only", "Bounty withdrawn", "Reserved for @dev"])
def test_mixed_restrictions(condition):
    body = "Contest prize $900\n\nSeparate fixed bounty $180 for implementing Python support."
    assert not scan(fake(note(1, condition), body=body))["opportunities"]


def test_synthetic_competing_work():
    events = [note(1, "/claim", "other", "NONE"),
              dict(event="cross-referenced", source=dict(issue=dict(
                  html_url="https://github.com/acme/lib1/pull/47", state="open")))]
    data = scan(fake(*events, body="Bounty $660 after approval and merge"))
    assert not data["opportunities"]
    assert "660" in data["held"][0]["advertised_amounts"]
    assert not miner(fake(*events, body="Bounty $660 after approval and merge")).brief.startswith("Found")

@pytest.mark.parametrize("body,expected", [
    (text, expected) for expected, texts in [(None, [
            'Reward $220\nOnly first place receives payment.',
            'Bounty $220 for the highest scoring submission.',
            'Bounty $220\nThe panel picks one of the competing submissions.',
            'Bounty $220\nPaid only if you are selected as a finalist.',
            'Bounty $220\nPayout depends on community voting.',
            'Bounty $220\nPayment is conditional on sponsor approval.',
            'Reward $220\nChosen by a jury.',
            'Python payout $220\nAutomatically generated opportunity report\nRisk score: 8/10',
            'Bounty TBD; cloud invoice $220',
            'Bounty $220 for a different issue.',
            'Bounty $220. This amount refers to last year only.',
            'Separate fixed bounty $220 for fixing the API.\nOnly the winner receives the prize.',
            'Bounty $220 per day after PR approval',
            'Bounty $220. Payment pending PR approval and sponsor approval.',
            'Reward $220 paid on merge in tokens',
        ]), ("220", [
            'Fix a contest API. Fixed bounty $220 after merge.',
            'Reward $220 once the PR is approved and merged.',
            'Bounty $220 pending approval of the pull request.',
            'Bounty $220 on acceptance of the patch.',
            'Fix the prize pool widget. Reward $220 after merge.',
            'Competition prize $1000.\n\nStandalone task: fix Python testing. Fixed reward $220 on merge.',
            'Bounty $220 to implement winner selection in the UI',
            'Bounty $220 for the Python parser after the PR is merged',
            'Fix a Python parser for the hackathon website. Fixed bounty $220',
        ])] for text in texts
])
def test_independent_cases(body, expected):
    assert decision(body, expected) == "correct"


@pytest.mark.parametrize("text,expected", [
    ("Only the winner is paid.", False), ("Payment requires an approved PR.", True),
    ("The price is for another issue.", False), ("The award goes to the highest score.", False),
])
def test_comment_scope(text, expected):
    assert bool(scan(fake(note(1, text), body="Fixed reward $220"))["opportunities"]) == expected


def test_generated_receipts_with_different_analysis():
    a, b = snow(1), snow(3)
    b["body"] += '\n"why": "Score 90/100, no hard flags."'
    assert "duplicate announcement (1)" in miner(Fake(items=[a, b])).answer


def test_mixed_task_retains_competing_terms():
    body = "Contest prize $900; separate fixed bounty $180 for fixing the exporter."
    for terms in ("Payment in shares", "Only if funded", "Another reward $350", "Already assigned to @dev"):
        assert not scan(fake(note(1, terms), body=body))["opportunities"]


def test_repeat_fixed_announcement():
    def source():
        return Fake(items=[issue(n, title="Python bounty announcement: migrate CSV reader",
                                 html_url=f"https://github.com/example/repo/issues/{n}",
                                 body="Bounty $210 after merge.\nTask: https://tasks.invalid/tickets/csv-123")
                           for n in (1, 2)])
    data = scan(source())
    assert len(data["opportunities"]) == 1
    assert data["coverage"]["rejected"]["duplicate_announcement"] == 1
    assert miner(source()).brief.startswith("Found 1")


@pytest.mark.parametrize("body", [
    "Reward $300 for winning the challenge.",
    "Bounty $300 \u2014 Only the top-ranked submission gets paid.",
    "Reward $300\nPayment depends on leaderboard ranking.",
    "Reward $300 for placing in the top three.",
    "Bounty $300 only if selected among competing submissions.",
    "Bounty $300\nCompensation depends on judging.",
    "Bounty $300 for the highest-ranked entry.",
    "Reward $300 if your submission wins.",
    "Bounty $300\nA jury chooses one submission for payment.",
])
def test_competitive_payment(body):
    assert decision(body, None) == "correct"


@pytest.mark.parametrize("amount", ["", "$900 ", "$180 ", "$1,250.75 ", "USD 500 ", "500 USD "])
@pytest.mark.parametrize("restriction", [
    "Only the winner of the {}contest can claim this bounty.",
    "This bounty is restricted to winners of the {}challenge.",
    "You must win the {}competition to be eligible.",
])
def test_eligibility_independent_of_prices(amount, restriction):
    def source():
        return fake(note(1, restriction.format(amount)),
                    body="Separate fixed bounty $180 for fixing the parser.")
    result = scan(source())
    answer = miner(source())
    assert not result["opportunities"] and answer.brief.startswith("No qualifying")


@pytest.mark.parametrize("body", [
    "Fixed bounty $180 for implementing ranking logic.",
    "Reward $180 on successful completion.",
    "Bounty $180 for adding a judging dashboard.",
    "Reward $180 for fixing the top-ranked submission widget.",
    "Reward $180 after an accepted PR.",
    "Grand prize $900. Separate fixed bounty $180 for fixing the parser.",
    "Separate fixed bounty $180 for fixing the parser.\n\nUnrelated contest prize $800.",
])
def test_fixed_task_context(body):
    assert decision(body, "180") == "correct"


@pytest.mark.parametrize("condition", [
    "Reward $240 goes to whoever finishes first.",
    "Bounty $240. Payment is based on the judges' scores.",
    "Reward $240 only for the entry selected by judges.",
    "Bounty $240. Only the top 3 submissions will be paid.",
])
def test_selection_conditions(condition):
    assert decision(condition, None) == "correct"


def test_placing_restriction():
    def source():
        return fake(note(1, "To qualify for the bounty you must place first in the $100 contest."),
                    body="Separate fixed bounty $240 for fixing the API.")
    assert not scan(source())["opportunities"]
    assert not miner(source()).brief.startswith("Found")


@pytest.mark.parametrize("body", [
    "Bounty $240 for winning streak UI improvements.",
    "Only the winner receives the $900 prize. Independent fixed bounty $240 for fixing the API.",
])
def test_independent_task(body):
    assert decision(body, "240") == "correct"
