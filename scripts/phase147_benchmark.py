"""Offline paired structured and Telegraph decisions using synthetic GitHub evidence."""
from backend.tests.test_phase101 import fake, miner, scan

BLOCK = (
    "The issue is not assigned to @alice but to @bob",
    "Not assigned to @a but to @b",
    "Not reserved for @a, only for @b",
    "Not claimed by @a, but by @b.",
    "Reassigned from @a to @b",
    "Assigned to @alice and @bob",
    "Payment in shares only",
    "Payout is in virtual currency",
    "Compensation: equity",
    "Payment in loyalty miles",
    "This is a $125 reimbursement for expenses only",
    "Payment by stock options",
    "Fix credit card processing. Settlement in shares",
    "Fix reserved names. Task is reserved for @owner",
    "Reward $500",
)
ALLOW = (
    "Fix credit card processing", "Fix reserved names in Python",
    "Implement credit card authorization", "Fix the reserved namespace parser",
    "Not assigned to anyone", "No one has claimed the issue",
    "Implement equity chart rendering", "Payment by bank transfer only",
    "Fix the virtual currency parser", "Fix the shares table",
)


def check(text, expected):
    def source():
        return fake(body="Reward $125\n" + text)
    rows = scan(source(), checks=1)["opportunities"]
    answer = miner(source())
    if not expected:
        return not rows and answer.brief.startswith("No qualifying")
    return (len(rows) == 1 and rows[0]["reward"] == "125" and rows[0]["currency"] == "USD"
            and rows[0]["reward_source"] == rows[0]["url"] and rows[0]["coverage_complete"]
            and answer.brief.startswith("Found 1") and rows[0]["url"] in answer.sources)


if __name__ == "__main__":
    cases = [(text, False) for text in BLOCK] + [(text, True) for text in ALLOW]
    failures = [i for i, pair in enumerate(cases, 1) if not check(*pair)]
    print("Synthetic pairs", len(cases), "failed indices", failures)
    raise SystemExit(int(bool(failures)))
