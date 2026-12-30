# Phase 15.1 | Miner candidate

Historical results below. See [Phase 15.3](telegraph-phase153.md) for the
current draft slug, proposed rate cap, supported questions and limitations.

This branch has no registration or official validation result. The draft uses
the existing public HTTPS origin and external path /miner/v1/search. Confirm
the deployed revision and route after a separately approved release. The
health endpoint alone cannot prove which implementation is serving. Keep the
slug pending until the operator confirms lifetime uniqueness, public identity,
payout address and service terms. Check the dashboard sandbox, canonical
WEB_SEARCH_GENERAL schema, trusted host and actual capacity before signing.
The draft's one request per second is a peak, with a shared production
limit of six searches per minute by default. Do not promise sustained 1 RPS.

## Reproduction

Use a clean PowerShell session without credentials and the public repo venv.
Run the evaluation separately from the server. It calls the local ASGI app
and bypasses the outer production middleware.

```powershell
$env:BOUNTYSENSE_DB = Join-Path ([IO.Path]::GetTempPath()) ("miner-" + [guid]::NewGuid() + ".sqlite3")
python -m pytest backend/tests/test_phase151.py -q
python -m scripts.phase151_evaluation
python -m scripts.phase151_evaluation --live
python -m uvicorn backend.app.api.miner:app --host 127.0.0.1 --port 8015
```

From a second shell, try a public definition and an ambiguous subject.
For a separate GitHub scan use "Find Python bounties above $100". Respect
Retry-After. Live calls send public topics to providers. Never enter secrets.

```powershell
$uri = "http://127.0.0.1:8015/miner/v1/search"
Invoke-RestMethod -Method Post -Uri $uri -ContentType application/json -Body '{"query":"Define osmosis"}'
Invoke-RestMethod -Method Post -Uri $uri -ContentType application/json -Body '{"query":"What is Mercury?"}'
```

Expect answer, sources and one plain brief up to 80 characters on success.
Ambiguity can return 422, missing evidence 404, contention 429, and upstream
problems 502, 503 or 504. Do not count errors as successful answers.

## Scope and evidence

The 42 fixed prompts were selected before implementation. Routing alone
matched 8 before and 42 after. The second anonymous public run on December
29 returned 37 answers, four expected refusals and one ambiguous acronym
(TCP). Median 1096.5 ms and p95 1584 ms include refusals. The first run had
one timeout during an interrupted session. Of 37 answers, 35 matched the
frozen concept patterns. Gravity and Jane Austen missed literal terms.
All 37 had expected HTTPS citation hosts. Five links checked separately
returned HTTP 200 and mentioned the expected topic (Gravity, Jane Austen,
Photosynthesis, Italy/Rome, NumPy). Neither keyword nor URL checks certify
factual correctness. The sample emphasizes definitions and biographies.
No new live bounty availability or ranked routing measurement is included.

The public provider sends a bounded subject to the English Wikipedia API,
accepts matching introductions with a revision citation and rejects
disambiguations. Keep contributor attribution, revision links and CC BY-SA
4.0 terms with excerpts. Verify any additional article-specific terms before
redistribution. Maintain the contact URL in the User-Agent and observe
[Wikimedia API policy](https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_API_Usage_Guidelines)
and [reuse terms](https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use).
Country classifications reflect World Bank records. An exact topic lookup
cannot answer arbitrary news, comparison, financial or multi-hop questions.
A 120-second process cache and host pacing apply to these public lookups.
Two public requests may wait up to two seconds for the existing shared
slot. GitHub verification budgets and zero-result rules are unchanged.

## MCP and evidence checklist

1. Use the [official integration](https://anjoman.ai/dashboard/integrations)
   in VS Code. Follow the [MCP guide](https://anjoman.ai/docs/using/mcp-server).
   For the pinned stdio entry and metadata probe see
   [Phase 6](telegraph-phase6.md). Confirm the editor lists the tools.
   Keep secrets out of workspace files, recordings and logs.
2. Only after separate approval, select the supported network, account and
   nonzero spend caps. Check current tool schemas and pricing. Use
   telegraph_ask for a real developer decision with WEB_SEARCH_GENERAL
   and query parameters. After activation, use telegraph_ask_miner for
   a fresh direct test. Confirm the serving identity before claiming credit.
3. Record client and server versions, UTC time, network, canonical intent,
   sanitized input, delivered result and citations, registration and request
   IDs, actual route, latency, cost and matching receipt or debit. Record
   errors and limitations. Separate direct calls from verified ranked use.
   Keep private proofs in the approved review channel. Local tests and tool
   enumeration alone do not demonstrate delivery.
