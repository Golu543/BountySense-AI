# BountySense AI • Evidence review v2
This add-on requires the v1 discovery module. Extract at the project root. It adds verify.py, test_verify.py and this guide. No new packages.

## Windows PowerShell

    python -m pytest backend/tests -q
    $v = python -m backend.app.integrations.github.verify --language Python --pages 2 --limit 15 | ConvertFrom-Json
    $v | Select-Object scanned, eligible_for_checks, checked, complete_checks
    $v.skipped_counts
    $v.warnings
    $v.results | Format-Table repo,status,comments_seen,proposal_signals,open_prs_seen,timeline_complete
    $v.results | ForEach-Object { $_.evidence } | Format-List kind,role,excerpt,url
    $v.skipped | Where-Object status -eq check_negative_signal | ForEach-Object { $_.evidence } | Select-Object -First 5
    $v.manual_review

Optional: --title-search uses bounty in the title instead of the label. --minimum and --maximum set the assumed dollar range, default 50-500. The API is read-only. No token is needed for small public searches. GITHUB_TOKEN is optional. Keep it private. No .env file is loaded.

## Interpretation
This runs a fresh search, so page membership can change. It applies v1 filters and scans issue descriptions for positive and negative signals. It prioritizes amount evidence and samples different repositories first. For up to --limit issues (default 5), it checks GitHub timeline events, including comments and PR cross-references, up to --depth pages per issue (default 2). Each page contains at most 100 events. On errors inspect warnings and retry later. Search errors exit with a nonzero status.

- eligible_for_checks counts issues left for timeline checks, not users eligible to be paid. checked counts attempts including errors. complete_checks counts completed timeline checks.
- manual_review requires one in-range dollar amount in payment context attributed to a human owner, member or collaborator, with no detected conflict or exclusion and sufficient timeline coverage. This association is a heuristic. It cannot prove the author's authority, currency, funding, payout region or actual payment. Verify the original links.
- Negative signals are conservative. A commenter may be wrong or outdated. Check excerpts. Patterns use English and can miss multilingual, quoted or multiline terms.
- open_prs_seen counts distinct open PR URLs in observed cross-references. They may be unrelated. Zero does not rule out competition. proposal_signals counts selected claim markers. timeline_complete covers pagination and comment count only.
- No external posts, wallet access, MCP integration or Telegraph registration are performed.
