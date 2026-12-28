# Module 3 | Evidence-based review priority
Extract over the v1 + v2 project root. Python 3.10+ with existing dependencies. Run from the root.

    python -m pytest backend/tests -q
    python -m backend.app.services.rank backend/tests/fixtures/demo_rank.json

The example is synthetic. The two demo rows get 95 and 85. The third has no payout evidence. Never contact the example URLs.

## Review your own scan in Windows PowerShell
If the previous $v variable is gone, recreate it first.

    $v = python -m backend.app.integrations.github.verify --language Python --pages 2 --limit 15 | ConvertFrom-Json

Reuse the snapshot locally. Avoid committing scan data. Use a temporary file.

    $file = New-TemporaryFile
    $v | ConvertTo-Json -Depth 30 | Set-Content -Encoding UTF8 -Path $file.FullName
    $out = python -m backend.app.services.rank $file.FullName --skills "Python,pytest,React,TypeScript" | ConvertFrom-Json
    $out | Select-Object scanned,reviewed,ranked_count
    $out.held_counts
    $out.warnings
    $out.ranked | Format-List
    Remove-Item -LiteralPath $file.FullName

## How to read it
Only v2 manual_review records with complete timeline coverage, a matching role-linked issue citation, one consistent amount within range and known activity counts can rank. Earlier exclusions remain in skipped_counts. The shortlist is for manual inspection. Inspect comments for reversals, eligibility, active offers and prior solutions. Absence of PR links does not imply absence of competition.

Heuristic priority points: source role 45 owner, 40 member, 35 collaborator. Title matches earn 15 per distinct skill capped at 25. Activity starts at 30 and loses 10 per observed open PR and 5 per proposal marker, floored at zero. These weights are initial design choices and have not been calibrated against real payouts. Scores are neither payment probabilities nor predictions of selection. No model, network call, MCP request or payment is involved.
