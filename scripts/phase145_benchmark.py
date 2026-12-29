"""Offline counterfactuals. One timeline check per independent sample."""
from backend.tests.test_miner import Fake, issue
from backend.tests.test_phase101 import scan


def measure():
    def task(n, body, **other):
        return issue(n, title="Python parser", body=body, **other)

    def evaluate(items, wanted):
        source = Fake(items=items)
        result = scan(source, checks=1)
        rows = result["opportunities"]
        if len(source.timelines) > 1 or len(source.queries) > 3:
            raise AssertionError("Request ceiling exceeded")
        if rows and wanted is None:
            return "false_positive", len(source.timelines)
        if not rows and wanted:
            return "miss", len(source.timelines)
        if wanted:
            row, = rows
            if (row["url"], row["reward_source"], row["reward"], row["currency"],
                    row["payment"], row["coverage_complete"]) != (
                    wanted, wanted, "125", "USD", "unverified", True):
                return "wrong_evidence", len(source.timelines)
        return "correct", len(source.timelines)

    cases = []
    for text in ["All rights reserved.", "Fix reserved keywords.", "Not assigned to anyone.",
                 "Fix credit card logic.", "Implement in Python, not JavaScript."]:
        work = issue(title="Parser", body="Bounty $125\n" + text) if text.startswith("Implement") else task(1, "Bounty $125\n" + text)
        cases.append(([work], work["html_url"]))
    for body in ["Bounty $500 if funded", "Bounty $500 pending approval",
                 "Bounty $500 for members only", "Bounty $0"]:
        fixed = task(2, "Reward $125")
        cases.append(([task(1, body), fixed], fixed["html_url"]))
    for signal in ["Bounty claimed by @worker", "Assigned to @dev", "Reserved for @member",
                   "Bounty $125 in store credits", "Bounty $125/hour"]:
        cases.append(([task(1, "Reward $125\n" + signal)], None))
    cases.append(([issue(title="Dependency Dashboard", body="Update Python", user={
        "type": "Bot", "login": "automation"}, author_association="NONE")], None))

    outcomes = [evaluate(*case) for case in cases]
    return dict(cases=len(cases), correct=sum(k == "correct" for k, _ in outcomes),
                misses=sum(k == "miss" for k, _ in outcomes),
                false_positives=sum(k == "false_positive" for k, _ in outcomes),
                wrong_evidence=sum(k == "wrong_evidence" for k, _ in outcomes),
                timeline_calls=sum(n for _, n in outcomes), noise_calls=outcomes[-1][1])


if __name__ == "__main__":
    result = measure()
    print("Synthetic, one check per case", result)
    raise SystemExit(int(result["correct"] != result["cases"] or result["noise_calls"] != 0))
