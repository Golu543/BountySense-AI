# BountySense local API v4
Extract backend and docs into the same project root as v1–v3. Run in PowerShell with the existing virtual environment active.

    python -m pip install -r backend/requirements-api-v4.txt
    python -m pytest backend/tests -q
    python -m uvicorn backend.app.api.main:app --host 127.0.0.1 --port 8000

Open http://127.0.0.1:8000/docs for interactive requests. Stop with Ctrl+C. Local development only. No authentication or public deployment is configured.

## Check the service in a second PowerShell window

    $base = "http://127.0.0.1:8000"
    Invoke-RestMethod "$base/health"
    (Invoke-RestMethod "$base/v1/demo").ranked | Format-Table title,priority
    $json = @{language="Python"; pages=2; limit=3; depth=1; skills=@("python","pytest","fastapi")} | ConvertTo-Json
    $scan = Invoke-RestMethod "$base/v1/search" -Method Post -ContentType "application/json" -Body $json
    $scan | Select-Object scanned,reviewed,complete_checks,unchecked,partial,ranked_count
    $scan.warnings
    $scan.preview
    $scan.ranked | Format-List

Health does not check GitHub. Demo uses synthetic data only. Search fetches public issues, filters them, reads selected timelines, then ranks leads. Mode label uses the bounty label. Mode title searches bounty in the title. One page requests up to 50 items. Each call makes at most pages + limit times depth GitHub requests. One scan runs per process. Keep limits small. A public-only read token via GITHUB_TOKEN is optional. Never send tokens in JSON or share them in screenshots.

Partial indicates warnings, pending checks or incomplete timelines within the sample. Zero ranked leads means there is no match in the completed checks. It does not prove no paid work exists. Scores prioritize human review only. The preview is a local response-format example, without Telegraph registration, natural-language query handling or MCP execution.

HTTP errors: 422 invalid fields, 429 concurrent scan, 502 invalid upstream result, 503 denied or rate limited search, 504 search timeout. Timeline errors may return HTTP 200 with partial=true. Read warnings before interpreting results.
