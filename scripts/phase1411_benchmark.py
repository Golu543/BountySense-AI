"""Offline excerpt replay and synthetic controls. No complete public timelines retained."""
from backend.app.integrations.github import offers
from backend.tests.test_miner import Fake, issue
from backend.tests.test_phase101 import fake, miner, scan


def snow(n):
    # Sanitized excerpts. Local fixture IDs, author placeholders and timestamps
    # are test metadata, not historical evidence.
    return issue(n, html_url=f"https://github.com/cyptnewbie/snowgate/issues/{n}",
                 title="SnowGate receipt: GO Winter hackathon - $2,500 grand prize",
                 body='"description": "Winners announced by email, paid in cash."\n'
                      '"reward_usd": 2500,\n"$2,500 prize pool is real money, not points",\n'
                      '"approximately $312/hour if you win"')


def warp(n):
    amount, comments, task = {
        3: (440, 42, ""), 5: (660, 32, "Inline Image Editing"),
        6: (660, 39, "Enhanced Image Preview"),
    }[n]
    terms = "" if n == 3 else ("\nPayment is made only at 100% completion.\n"
                               "Payment is processed only after the pull request is approved and merged.")
    return issue(n, html_url=f"https://github.com/warpspeedopen-source/warpspeed-bounties/issues/{n}",
                 title=f"[PAID BOUNTY - ${amount}] {task}", comments=comments,
                 body=f"## Reward\n${amount}{terms}"), str(amount)


# Synthetic, independently labeled decision pairs. None means no fixed offer.
CASES = [
    ("Grand prize $900 for the best submission", None),
    ("Bounty $180\n\nOnly the winner will be paid.", None),
    ("Reward $180\nJudges select the best entry.", None),
    ("Grant competition\nReward $180", None),
    ("Reward $180 for the top three leaderboard entries", None),
    ("Bounty $180\nPrize pool split among finalists.", None),
    ("Hackathon challenge\nBounty $180 for building a parser", None),
    ("Prize $180", None),
    ("Bounty analysis report\nEstimated payout $180\nReward $180", None),
    ("Syndicated from another project\nBounty $180", None),
    ("Bounty details pending. Hosting costs $180", None),
    ("Bounty $180 in shares", None),
    ("Bounty $180 if funding is approved", None),
    ("Reward $180", "180"),
    ("Bounty $180 upon PR acceptance", "180"),
    ("Bounty $180 for fixing the leaderboard UI", "180"),
    ("Reward $180 after the pull request is approved and merged", "180"),
    ("Bounty $180 subject to PR approval and merge", "180"),
    ("Hackathon grand prize $900\n\nSeparate fixed bounty $180 for fixing the Python parser.", "180"),
    ("Contest prize $900; independent fixed reward $180 for implementing the Python CLI.", "180"),
]


def decision(body, expected):
    rows = scan(fake(body=body))["opportunities"]
    answer = miner(fake(body=body))
    found = answer.brief.startswith("Found")
    if expected is None:
        return "fp" if rows or found else "correct"
    if not rows or not found:
        return "fn"
    row, = rows
    if (row["reward"] != expected or row["currency"] != "USD" or row["payment"] != "unverified"
            or row["reward_source"] != row["url"] or row["url"] not in answer.sources
            or f"advertised ${expected} " not in answer.answer):
        return "evidence"
    return "correct"


def retained(n):
    item, amount = warp(n)
    row = offers.audit(item, [], False, 0, 100000)
    return (not row["timeline_complete"] and any(
        e["kind"] == "repo_role_amount" and e["amounts"] == [amount] and e["url"] == item["html_url"]
        for e in row["evidence"]) and not miner(Fake(items=[item])).brief.startswith("Found"))


if __name__ == "__main__":
    from collections import Counter
    outcomes = Counter(decision(*case) for case in CASES)
    false_leads = sum(miner(Fake(items=[snow(i)])).brief.startswith("Found") for i in (1, 3))
    partial = sum(retained(i) for i in (3, 5, 6))
    print("Synthetic", dict(outcomes), "SnowGate false leads", false_leads,
          "WarpSpeed incomplete with amounts", partial)
    raise SystemExit(int(outcomes["correct"] != len(CASES) or false_leads or partial != 3))
