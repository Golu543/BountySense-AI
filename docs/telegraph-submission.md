# BountySense AI | Mission 09 provider guide

**Candidate only.** Registration, activation, independent evaluation, deployment
of this revision and proven Telegraph delivery remain pending. The public
dashboard and the callable Miner are separate interfaces. The dashboard's
demo uses synthetic examples. Do not submit those as live results.

## Reproduce locally

Use the [README](../README.md) installation steps and an isolated PowerShell
session without credentials. These commands use a fresh local database.

```powershell
$env:BOUNTYSENSE_DB = Join-Path ([IO.Path]::GetTempPath()) ("review-" + [guid]::NewGuid() + ".sqlite3")
python -m pytest backend/tests/test_submission.py -q
python -m uvicorn backend.app.api.miner:app --host 127.0.0.1 --port 8015
```

In a second shell, run one request at a time. Public requests send the
necessary topic or repository to the named source. Never enter private data.

```powershell
$uri = 'http://127.0.0.1:8015/miner/v1/search'
$body = @{query='Latest GitHub release of pallets/flask'} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri $uri -ContentType application/json -Body $body
```

Check each successful result for a grounded answer, a list of sources and
one plain brief up to 80 characters. Follow numbered citations before relying
on a result. Some honest empty GitHub searches have no qualifying sources.
A 404 means no verified match, 422 requests clarification or rejects an
unsupported constraint, 429 means busy or rate limited, and upstream failures
may return 502, 503 or 504. Respect Retry-After. Queries share one search slot.
Two public callers can wait briefly. The production default is six searches
per rolling minute across the service.

| Example query | Evidence and limits |
|---|---|
| Latest release of pallets/flask | GitHub-designated latest published, non-draft, non-prerelease release. Check tag and publication time. This may differ from highest semantic version. |
| Recent commits in python/cpython | Up to five default-branch SHA links with committer times within seven days. Excludes other branches, PR and issue activity. |
| Latest stable PyPI version of httpcore | PyPI project version with a conservative numeric or post-release check. No inference about compatibility. |
| Find papers on solar cells since 2025 | Up to three Crossref title matches from twelve records. Requires full publication date in the requested range and DOI. Use a year or ISO day within 1,825 days. Latest studies use a 90-day inclusive window. |
| Python bounties posted in the last 24 hours | GitHub issue creation time, independently checked in UTC. Also accepts today, this week (Monday start) or last 7 days. Reward announcements can be newer than issues. No guarantee of funds or acceptance. |
| When was the Berlin Wall built? | Cited Wikipedia introduction with direct evidence. Narrow text rules can miss facts or misinterpret complex clauses. |
| Who is Jordan? | Expect clarification when a person cannot be established. |
| Latest ECB reference rate of EUR to AUD | Dated ECB reference rate for information only. Reject future publications or those older than three UTC dates, including on cache hits. No live trading quote. |

Public metadata is cached in process for 60 seconds for dated research,
GitHub repository lookups and version requests, otherwise 120 seconds.
GitHub issue verification uses its separate SQLite freshness and quota
controls. Check the oldest timestamp, pending work and incomplete coverage.
The service is English-first, with constrained requests and no arbitrary
URL fetching. A source match alone cannot establish factual accuracy.
For example, [a published measurement](https://doi.org/10.1080/17538940902746082)
reports 7,088 km for the Nile, while [another reference](https://www.slsc.org/wp-content/uploads/2017/04/nileeducatorguide.pdf#page=14)
gives 6,650 km. Report the method and source where figures differ.

## Evidence and costs

On December 30, 2026 a local ASGI challenge with anonymous public sources
returned 12 HTTP 200 responses and one expected 422 across 13 sequential
queries. Eleven supplied factual results. The twelfth was an empty partial
bounty review (35 issues, four completed checks). Median elapsed time was
1.116 s, maximum 7.169 s including the refusal. These are point-in-time
development observations before final parser refinements. They exclude
network routing and production middleware and do not estimate judge scores.

Examples include [Flask 3.1.3](https://github.com/pallets/flask/releases/tag/3.1.3),
[a CPython commit](https://github.com/python/cpython/commit/1551d53b490ac639bc0822a0d6ee5402ef724147),
[solar-cell publication metadata](https://doi.org/10.35429/jea.2026.13.34.2.1.8)
and [the Mars excerpt](https://en.wikipedia.org/w/index.php?oldid=1386823204).
The feed and latest results change. Record actual responses and timestamps
during review. See [the previous evaluation](telegraph-phase153.md) for the
different 32-query set and simulated capacity. No paid requests were made.

Actual serving cost and protocol price are pending. Over one measured UTC
window record allocated hosting, CPU, memory, volume, egress and upstream
charges including failed attempts. Divide the sum by successful deliveries,
report the denominator and separate cached and uncached latency, errors,
uptime and protocol fees. If there are no deliveries, unit cost is unknown.
Do not treat anonymous public access as evidence of zero infrastructure cost.

## Attribution

[MIT](../LICENSE) covers project code. Preserve Wikipedia contributor credit,
revision URLs, excerpt notices and [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)
conditions. Respect [Wikimedia API policy](https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_API_Usage_Guidelines).
Use [GitHub metadata](https://docs.github.com/en/rest/releases/releases),
[PyPI](https://docs.pypi.org/api/json/), [Crossref metadata](https://www.crossref.org/documentation/retrieve-metadata/rest-api/rest-api-filters/),
[World Bank](https://datahelpdesk.worldbank.org/knowledgebase/topics/125589-developer-information)
and [ECB](https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html)
under applicable source terms. Linked code, publisher descriptions, papers
and third-party data retain their respective rights. Review redistribution
conditions before public serving.

## Registration and MCP evidence

1. Confirm CI, reviewed revision and separately approved deployment. Verify
   HTTPS health, readiness and the actual POST on
   `https://loving-magic-production.up.railway.app/miner/v1/search`.
   Test independently with fresh supported, ambiguous and failure inputs.
2. Recheck [canonical intent](https://devnode.telegraphprotocol.com/engine/v1/intents/WEB_SEARCH_GENERAL)
   and [slug lookup](https://devnode.telegraphprotocol.com/engine/validator/v1/miners/bountysense-dev-research-g543).
   The earlier lookup returned miner not found. No reservation is held.
3. In [Earn](https://anjoman.ai/dashboard/earn) use the pre-registration
   sandbox with the [draft](../config/telegraph-miner.draft.yaml).
   The dashboard requires an integer. Revalidate the exact draft with
   `rate_limit_per_sec: 1`, the smallest positive node-side cap in whole
   requests per second. [Zero disables the cap](https://anjoman.ai/docs/miners/yaml-config).
   Sandbox schema acceptance does not guarantee sustained capacity.
   At one request per second, a fresh six-request budget is exhausted in
   six calls. The seventh request receives HTTP 429 until the oldest call
   leaves the rolling window. The production guard
   shares six searches per rolling minute across all callers, including
   cache hits. Confirm supported pacing (e.g. 12 seconds between requests
   with one slot per minute left for other callers) and HTTP 429 Retry-After
   handling before registration. If the node cannot respect that budget,
   pause registration. Keep public and upstream protections enabled.
4. Only after explicit approval follow the [registration guide](https://anjoman.ai/docs/miners/miner-registration).
   Confirm identity, payout address, exact intent, price, network, gas and bond.
   Save pinned YAML URL, SHA-256, transaction and registration ID separately.
   Verify active status at `/api/miners/{id}` and inspect
   `/api/miners/{id}/validation` against [validation rules](https://anjoman.ai/docs/miners/miner-validation).
   An HTTP response alone does not demonstrate intelligence quality.
5. Install the [official integration](https://anjoman.ai/dashboard/integrations)
   in a supported client. Confirm tool discovery, select the supported network
   and set explicit nonzero per-request and daily limits privately. Only with
   spending approval run a genuine mission-related `telegraph_ask` for a
   developer decision using the current tool schema. After activation use
   `telegraph_ask_miner` to verify direct service independently.
6. Record client/version, UTC time, sanitized query, intent, actual result,
   sources, network, request ID, served provider, route, latency, delivery
   and matching debit or receipt. Distinguish direct and ranked evidence.
   Never publish secrets or private account data. Record failed checks too.
   Tool discovery, a payment challenge and local ASGI are insufficient.

See [demo and submission drafts](submission-drafts.md). All external actions
and approvals remain with the operator.
