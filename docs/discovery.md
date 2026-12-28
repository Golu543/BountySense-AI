# BountySense AI | Discovery v1

Extract into the project root with the venv activated. Requires Python 3.10+, requests and pytest. No token needed for public searches. If needed set GITHUB_TOKEN privately in the environment. No .env file is read.

Run from the root in PowerShell:

    python -m pytest backend/tests/test_discovery.py -q
    $r = python -m backend.app.integrations.github.discovery --pages 2 --language Python | ConvertFrom-Json
    $r.counts
    $r.candidates | Format-List title,url,reason
    $r.other_results | Select-Object -First 5 title,reason
    python -m backend.app.integrations.github.discovery --title-search --language TypeScript

The two modes search the bounty label or the word bounty in titles. GitHub repository language is a proxy for skills. Each page requests 50 open issues, newest first. Pages are deduplicated within a run. Check warnings for incomplete searches. Use --minimum and --maximum for the title amount filter (defaults 50 and 500).

Manual review means the title contains a plausible amount in range and no tested exclusion matched. Dollar signs are ambiguous. Text filters can miss restrictions or exclude valid offers. Only the first matching reason is returned. No comments, competing PRs, payer history, currency, approval or regional eligibility are verified. Inspect original links before acting. This CLI does not post, claim, or submit work.

Local checks on Dec 25, 2026, one page per search:
- Python label: 32 possible reposts, 2 unpaid signals, 16 unclear amounts.
- TypeScript title: 25 proposals or claims, 13 unclear amounts, 12 assigned.
- No shortlisted leads in these samples. Results vary over time.

Next: fetch maintainer statements and linked PRs, preserve evidence URLs, and validate the Telegraph provider against its live schema and MCP.
