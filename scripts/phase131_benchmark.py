"""Deterministic discovery audit. No network unless --live is explicitly passed."""
import argparse
import asyncio
from datetime import datetime, timezone
import json

from backend.app.integrations.github.miner import GitHub
from backend.app.services.opportunities import Profile, report

PROFILE = Profile(skills=["python", "react", "typescript"])


def offline():
    from backend.tests.test_miner import issue
    from backend.tests.test_phase101 import fake, note, scan

    # Fixed task-level expectations, independent of GitHub search and sorting.
    cases = [
        ("ordinary", "Fix Python parser", "Bounty $150", "150"),
        ("title", "Python bounty 125 USD", "", "125"),
        ("module", "Parser bug", "Module: src/parser.py\nBounty $100", "100"),
        ("comment", "Fix Python parser", "", "175"),
        ("subscription", "Python resource", "Paid subscription $125/month", None),
        ("environment", "Fix alignment", "Environment: Python 3.13\nReward $20", None),
        ("url", "Fix wording", "https://github.com/python/docs\nBounty $50", None),
        ("reproduction", "Fix screen", "Tested with Python\nReward $70", None),
        ("claim", "Python task", "Bounty $150", None),
        ("conditional", "Python task", "Bounty $150 if funded", None),
        ("crypto", "Python task", "Bounty $150 in ETH", None),
        ("untrusted", "Python bounty 200 USD", "", None),
        ("incomplete", "Python task", "Bounty $150", None),
        ("conflict", "Python bounty 200 USD", "Reward $150", None),
    ]
    errors = []
    for name, title, body, amount in cases:
        events = {"comment": [note(1, "Bounty 175 USD")],
                  "claim": [note(2, "/claim", "dev", "NONE")]}.get(name, [])
        upstream = fake(*events, title=title, body=body,
                        author_association="NONE" if name == "untrusted" else "OWNER")
        upstream.more = name == "incomplete"
        rows = scan(upstream, PROFILE)["opportunities"]
        if amount is None:
            if rows:
                errors.append((name, "false positive"))
            continue
        if not rows:
            errors.append((name, "false negative"))
            continue
        row, = rows
        url = issue()["html_url"] + ("#issuecomment-1" if events else "")
        if (row["reward"], row["currency"], row["reward_source"], row["payment"],
                row["availability"], row["matched_skills"], row["coverage_complete"]) != (
                amount, "USD", url, "unverified", "available_for_review", ["python"], True):
            errors.append((name, "evidence mismatch"))
    extra = paired_checks(errors)
    recovery = recovery_checks(errors)
    print("Synthetic cases", len(cases) + extra + recovery, "mismatches", errors)
    return len(errors)


def paired_checks(errors):
    """Vary price and wording independently of the discovery implementation."""
    import httpx
    from backend.app.services.telegraph import BountyProvider
    from backend.tests.test_miner import issue
    from backend.tests.test_phase101 import fake, scan

    count = 0
    for price, amount in [("100 USD", "100"), ("$207.50", "207.50"), ("USD 84", "84")]:
        for suffix, fixed in [
            ("/hour", False), (" / hour", False), ("/week", False),
            (" annually", False), (" per month", False), (" a day", False),
            (" discount", False), (" worth of tokens", False), (" in store credits", False),
            (" plus a coupon", False), (" and merchandise", False), (" in USDC", False),
            (" for fixing subscription settings", True), (" for equivalent output", True),
            (" for implementing hourly charts", True), (" after merge", True),
        ]:
            title = f"Python bounty {price}{suffix}"
            rows = scan(fake(title=title, body=""), PROFILE)["opportunities"]
            answer = asyncio.run(BountyProvider(GitHub(httpx.MockTransport(
                fake(title=title, body="")))).search("Python bounties"))
            count += 1
            if bool(rows) != fixed:
                errors.append((title, "false negative" if fixed else "false positive"))
            elif rows and (len(rows) != 1 or rows[0]["reward"] != amount
                           or rows[0]["currency"] != "USD" or rows[0]["payment"] != "unverified"
                           or rows[0]["reward_source"] != issue()["html_url"]):
                errors.append((title, "structured evidence"))
            if (answer.brief.startswith("Found") != fixed or len(answer.brief) > 80
                    or (" advertised " in answer.answer) != fixed
                    or fixed and (f"${amount} " not in answer.answer or answer.sources != [issue()["html_url"]])):
                errors.append((title, "Telegraph evidence"))

    for task, expected in [
        ("Module: src/example.py.md", []), ("Target file: a.py.bak", []),
        ("Module: src/example.py (do not modify)", []), ("Module: src/parser.py", ["python"]),
        ("The project uses TypeScript. Implement Python support.", ["python"]),
        ("Environment: Python 3.10. Implement the fix in React.", ["react"]),
        ("Environment: Python 3.10. Implement React and TypeScript support.", ["react", "typescript"]),
        ("Historical reference: Python", []),
    ]:
        count += 1
        rows = scan(fake(title="Parser", body=task + "\nReward $125"), PROFILE)["opportunities"]
        if [r["matched_skills"] for r in rows] != ([expected] if expected else []):
            errors.append((task, "skill evidence"))
    return count


def recovery_checks(errors):
    """Two SQLite restart scenarios with one timeline request available per pass."""
    from pathlib import Path
    from tempfile import TemporaryDirectory
    import httpx
    from backend.tests.test_miner import issue, comment
    from backend.tests.test_phase101 import scan

    for recover in (True, False):
        calls = []
        task = issue(title="Python fix", comments=1)

        def handler(request):
            if request.url.path == "/search/issues":
                items = [task] if request.url.params["page"] == "1" else []
                return httpx.Response(200, json=dict(items=items, total_count=31, incomplete_results=False))
            calls.append(request.url.params["page"])
            events = [comment(task, "Confirmed")] if recover and len(calls) > 1 else []
            return httpx.Response(200, json=events)

        with TemporaryDirectory() as temp:
            scans = [scan(handler, PROFILE, db=Path(temp) / "replay.db", checks=1)
                     for _ in range(3 if recover else 4)]
        before, last = scans[:-1], scans[-1]["coverage"]
        if (any(s["coverage"]["page"] != 1 or s["coverage"]["next_page"] is not None
                or s["opportunities"] or s["coverage"]["retryable"] != 1 for s in before[:-1])
                or calls != ["1"] * len(before) or last["page"] != 2
                or before[-1]["coverage"]["next_page"] != 2
                or before[-1]["coverage"]["terminal_incomplete"] != int(not recover)
                or bool(before[-1]["opportunities"]) != recover):
            errors.append(("replay" if recover else "exhaustion", "pagination or evidence"))
    return 2


async def live():
    # No token, persistent database, automated pagination or external board fetch.
    github = GitHub(checks=8)
    start = datetime.now(timezone.utc)
    data = report(await github.search(PROFILE))
    print(json.dumps(dict(start=start.isoformat(), queries=PROFILE.queries(),
                          coverage=data["coverage"], requests=dict(github.stats),
                          issues=[{k: r[k] for k in ("url", "reason", "reward_review",
                                  "matched_skills", "coverage_complete", "reward_source")}
                                  for r in data["opportunities"] + data["held"]]), indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Run one anonymous public GitHub scan")
    if parser.parse_args().live:
        asyncio.run(live())
    else:
        raise SystemExit(bool(offline()))
