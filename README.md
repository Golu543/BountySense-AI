# BountySense AI

**Discover opportunities. Verify evidence. Contribute smarter.**

BountySense AI helps developers review public GitHub issues that advertise paid open-source work. It brings reward statements, competing work, eligibility signals and source links together so you can decide what to investigate next.

A ranked issue is a lead for manual review. Confirm availability, eligibility, amount, settlement method and payout terms directly with the project before starting work.

![Dashboard with synthetic opportunities](docs/screenshots/demo.png)

[Discovery](docs/screenshots/discover.png) · [Evidence drawer](docs/screenshots/evidence.png) · [Analytics](docs/screenshots/analytics.png) · [Mobile](docs/screenshots/mobile.png)

These screenshots show the Phase 11 dashboard. Later builds use “Review completed” for timeline coverage and include the [Phase 11.1 improvements](docs/frontend-phase111.md).

## What you can do

- Ask a supported question in English or filter by skills, USD range, difficulty and competition.
- Inspect the original issue, reward source, score breakdown, claim signals and linked pull requests.
- Review held results by reason. An empty ranking can reflect incomplete coverage, missing evidence or competition.
- Save snapshots and notes in your browser, compare scans and export selected cards as JSON.
- Explore a small synthetic collection without contacting GitHub.

## Architecture

```mermaid
flowchart LR
    Browser["Browser"] -->|HTML and assets| Host["FastAPI · one worker"]
    Browser -->|same-origin /api| Host
    Client["API client"] -->|native routes| Host
    Host --> Demo["Synthetic fixture"]
    Host --> Search["Query parser and discovery"]
    Search --> GitHub["Public GitHub API"]
    Search --> Public["Supported public lookups"]
    Search --> Store[("SQLite cache, quota and checkpoints")]
    Search --> Review["Evidence and availability checks"]
    Review --> Ranking["Ranked and held results"]
    Ranking --> Host
```

The combined host serves the built React application and JSON API on one port. During development Vite proxies the dashboard's API requests to the separate FastAPI miner host.

## Quick start on Windows

Use PowerShell 5.1 from the repository root with Python 3.13, Node.js 24 and npm 11. Docker is optional. These commands install project-local dependencies. If you already have a virtual environment, you can give the new one a different name.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r backend/requirements-dev.txt
.\.venv\Scripts\python.exe -m pip check
Push-Location frontend
npm.cmd ci
npm.cmd run build
Pop-Location
```

### One local service

The following selects a fresh temporary database. Keep the same path between starts to reuse a review session.

```powershell
$env:BOUNTYSENSE_DB = Join-Path ([IO.Path]::GetTempPath()) ("bounty-" + [guid]::NewGuid().ToString("N") + ".sqlite3")
$env:PORT = "8000"
.\.venv\Scripts\python.exe -m backend.app.api.production
```

Open [the dashboard](http://127.0.0.1:8000). Choose **Demo mode**, open **Discover**, compare **Ranked** and **Held**, then inspect **View details**. Save a card and write a note. Repeat a synthetic search to see the trend in **Analytics**. **Exit demo** switches to a separate Live workspace. Page load checks readiness only. Search buttons in Live can use real upstream quotas.

### Two development servers

Run each block in its own terminal at the repository root.

```powershell
$env:BOUNTYSENSE_DB = Join-Path ([IO.Path]::GetTempPath()) ("bounty-dev-" + [guid]::NewGuid().ToString("N") + ".sqlite3")
.\.venv\Scripts\python.exe -m uvicorn backend.app.api.miner:app --host 127.0.0.1 --port 8002 --no-proxy-headers
```

```powershell
Set-Location frontend
npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open [Vite](http://127.0.0.1:5173). Use Ctrl+C to stop each server. Stop Vite before running a fresh npm install on Windows to release native module locks.

### Docker Compose

With a working Docker Engine and the Docker Compose CLI, run the following from the repository root.

```powershell
docker compose config --quiet
docker compose up --build --wait
Invoke-RestMethod http://127.0.0.1:8000/health
docker compose down
```

Compose publishes on loopback and retains SQLite in the named reviews volume. Local Docker validation covered the Linux image, browser navigation, graceful shutdown and data retention across replacement. See [deployment readiness](docs/deployment-readiness.md) for environment settings, operational limits and release checks.

## API examples

The combined host accepts the native paths below and their `/api` aliases. Use JSON for search requests. The last two calls can initiate public reads.

```powershell
$base = "http://127.0.0.1:8000"
Invoke-RestMethod "$base/health"
Invoke-RestMethod "$base/ready"
Invoke-RestMethod "$base/v1/demo"
$query = @{query='Find Python bounties above $100'} | ConvertTo-Json
Invoke-RestMethod "$base/miner/v1/search" -Method Post -ContentType 'application/json' -Body $query
$filters = @{skills=@('python','fastapi'); minimum_reward=20; maximum_reward=2000; currency='USD'; difficulty='any'; competition='low'; limit=10} | ConvertTo-Json
Invoke-RestMethod "$base/v3/opportunities" -Method Post -ContentType 'application/json' -Body $filters
```

The structured response includes opportunities, held rows, board references and coverage. The [v1 search](docs/api-v4.md) and [v2 search](docs/advanced-v5.md) endpoints also remain available. Rate-limited clients should pause and observe any Retry-After header.

## Evidence and limitations

Discovery merges overlapping results and schedules timeline checks across repositories. It tracks issue revisions, unfinished pages and quota state. Repository-role reward evidence, currency, task fit and complete public activity checks guide ranking. A board listing, contributor proposal or nominal amount alone cannot establish a qualifying offer. Open PRs can signal competition even when the work does not overlap.

Verification coverage measures public timeline reviews. Search is bounded, GitHub data changes and cached snapshots age. The deterministic query grammar has limited vocabulary. Use structured filters for precise requests. Auto-review requires a click and stops after at most three additional passes, on a stall or on upstream interruption.

The Telegraph-compatible adapter returns `answer`, `sources` and a plain `brief` of up to 80 characters. It checks specialized sources first, then uses Tavily when configured and optionally Brave. Keyless coverage is narrower. Search results can be incomplete, stale or contradictory. A 404 can be the correct response.

Registration 7843 was rejected with 0/5 answered on 30 December 2026. Activation, live validation of this revision and delivery evidence are pending. See the [operator guide and offline results](docs/telegraph-submission.md), [Windows MCP setup](docs/telegraph-mcp.md) and [submission drafts](docs/submission-drafts.md).

After building the dashboard, run the synthetic production-middleware evaluation from the repository root in a clean Python environment. It uses mocked upstream responses and temporary storage.

```powershell
python -m scripts.evidence_benchmark --subset main
python -m scripts.evidence_benchmark --subset holdout
```

## Privacy and security

- Keep tokens server-side. Anonymous GitHub use is supported. See [.env.example](.env.example) for placeholders.
- Live queries can send search terms to upstream services. Local SQLite stores public evidence and operational state. Browser-local notes, saved snapshots and history are unencrypted. Keep private information out of all input fields.
- Use one worker and one service instance with a local SQLite volume. Before public exposure, configure trusted hosts, TLS termination and access controls. The application has no user authentication.
- Do not include real databases, credentials, personal exports or raw logs in issues or contributions.

## Test and contribute

Run these checks from the repository root after installation and the frontend build. The browser option requires installed Chrome. The smoke harness injects synthetic GitHub responses and starts an isolated loopback service.

```powershell
$env:BOUNTYSENSE_DB = Join-Path ([IO.Path]::GetTempPath()) ("bounty-tests-" + [guid]::NewGuid().ToString("N") + ".sqlite3")
.\.venv\Scripts\python.exe -m pytest backend/tests -q
.\.venv\Scripts\python.exe -m scripts.phase8_benchmark
.\.venv\Scripts\python.exe -m scripts.phase9_benchmark
.\.venv\Scripts\python.exe -m scripts.phase10_benchmark
Push-Location frontend
npm.cmd run lint
npm.cmd run typecheck
npm.cmd run test
npm.cmd run build
Pop-Location
.\.venv\Scripts\python.exe -m scripts.production_smoke --browser
git diff --check
```

Keep contributions focused. Include a failing synthetic example for a bug, preserve evidence thresholds and document any API or configuration change. Separate mocked and live observations in reports.

## License

BountySense AI is licensed under the [MIT License](LICENSE). Copyright (c) 2026 Golu Sah.

Third-party libraries, fonts and icons retain their own licenses. When redistributing a built dashboard or container image, include the applicable third-party notices and license texts.
