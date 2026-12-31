# BountySense AI | Mission 09 provider guide

**Registration 7843 rejected.** Activation, deployment of the revised code
and verified delivery remain pending. The public
dashboard and the callable Miner are separate interfaces. The dashboard's
demo uses synthetic examples. Do not submit those as live results.

## Rejection diagnosis and search fallback

[7843 validation](https://devnode.telegraphprotocol.com/api/miners/7843/validation)
reported zero answers to five questions on 2026-12-30 at 11:04:18 UTC.
The published record lacks the individual inputs. The
[sandbox](https://anjoman.ai/docs/miners/validation-api) accepts some 4xx
responses as proof of reachability. Independent validation counts them as
unanswered. The [mapping](https://anjoman.ai/docs/miners/yaml-config)
uses a flat JSON object with only a string query. Do not wrap it in params.

Correlate the miner_request JSON line by UTC and server request_id.
invalid_request indicates a malformed body or contract, unsupported_query
a routing refusal, ambiguous_evidence a refusal after retrieval, search_limit
or busy a 429. Fields are restricted to query, body and extra. A false
upstream_attempted also occurs on cache hits. Never capture raw inputs.

The combined host at 55c121d reproduced two answers and three refusals
before retrieval. The USGS parser only understood magnitude counts,
keyless search blocked current questions and the strict opportunity
parser interpreted occupation words as filters. The previous local
challenge used different prompts and applied the guard only to its first
five development-app requests. This explains the reproduction, but the
node's individual questions and causes remain unknown.

Keyless retrieval uses fixed provider hosts. [MediaWiki search](https://www.mediawiki.org/wiki/API:Search)
can retry a title or phrase once. Leadership answers require an exact
organization match, a single CEO in the infobox and a revision within
30 days. A revision date is not independent confirmation of tenure.
World Bank population and nominal GDP answers specify the observation
year. [USGS](https://earthquake.usgs.gov/earthquakes/feed/v1.0/geojson.php)
day feeds must be at most 15 minutes old. Events are ordered by occurrence
and thresholds use unrounded magnitudes. GDELT can supply recent indexed
headlines subject to upstream availability. Its indexing date is not
the publication date. This is limited English retrieval under the
[general web search contract](https://devnode.telegraphprotocol.com/engine/v1/intents/WEB_SEARCH_GENERAL).
[Mission 09](https://github.com/telegraphprotocol/bounties/issues/197)
includes web search. Qualification still depends on independent judgment.

## Production evidence and offline replay, 31 December 2026

The [validation record](https://devnode.telegraphprotocol.com/api/miners/7843/validation)
also shows rejection at 13:05:26 UTC on 30 December, 0/5 answered and
routable false. The separate Railway regression group returned 2/5 HTTP
successes. ESA headquarters used an aggregator and Indonesia population
used the World Bank. The designer, language release and ocean research
questions returned 404 despite Tavily HTTP 200. Live snippets are unknown.

At `1bf8763`, five shortened Playground excerpts each returned 404 through
the combined app. Together they yielded five normalized results and ten
rejected relationship candidates. The revised parser accepted all five
individually and together. The combined replay evaluated eleven candidates,
rejected six for relationship and cited [one supporting page](https://www.edgepedia.org/sydney-opera-house).
It identifies Jørn Utzon. One individual result also explicitly credits a firm.
The completion team, monarch and jury member were excluded. Tests used
temporary excerpts, mock Tavily and an empty Wikipedia fallback.
Production logged 22 Tavily candidates. The replay cannot prove a live fix.

### Request and evidence path

1. Production middleware enforces limits and request IDs. The miner validates
   and normalizes queries. Bounty verification stays separate. Public search
   tries appropriate structured sources before eligible index and keyless fallbacks.
2. Tavily uses bearer authentication over HTTPS with redirects disabled.
   The client serializes calls, caps identity-encoded JSON at 512 KiB, honors
   Retry-After and cools down after auth, quota and capacity errors.
   Basic search requests publication dates and disables automatic parameters,
   generated answers, images and raw content.
3. Schema, citation and UTC freshness checks precede extraction. Recent
   research uses 90 UTC dates. Latest release searches allow a year of
   dated evidence. Cache age cannot establish publication date.
4. Keep headings and tables local. Bind actors and events to entities,
   versions to products and channels. Crossref supplies publication metadata.
   An excerpt or DOI cannot certify a scientific conclusion.
5. Reject unsafe, uncertain and conflicting claims. Rank by evidence and
   source quality, form a brief and validate the three fields. Domain
   heuristics cannot certify ownership or reachability. Complex clauses,
   ambiguous names and missing dates can still produce errors. A sample's
   newest announcement can lag the actual release.

### Offline reviewer checklist

Build the dashboard and install backend requirements per the README.
From the repository root in an isolated shell without keys run

```powershell
git hash-object scripts/evidence_cases.py
.\.venv\Scripts\python.exe -m pytest backend/tests -q
.\.venv\Scripts\python.exe -m scripts.production_smoke
.\.venv\Scripts\python.exe -m scripts.evidence_benchmark --subset main --details
.\.venv\Scripts\python.exe -m scripts.evidence_benchmark --subset holdout --details
```

The synthetic cases were fixed before tuning, Git blob
`21b59e37f6ae53cc13456fbb7461912253c41fc2`. Each uses production ASGI,
mock HTTP, a fresh guard and temporary database. Check expected text
markers and allowed sources against each brief and refusal reason. Scoring
requires all markers, contract and citation checks. It cannot detect every
misleading qualifier. Separate tests cover concurrency and quotas.

| Offline pass | Supported / answerable | Incorrect | Controls refused | HTTP 200/404/503/504 | Brief, citation per 200 | Calls (Tavily) | Median / P95 ms |
|---|---:|---:|---:|---|---|---:|---:|
| Main baseline | 20/36 | 5 | 14/18 | 25/27/1/1 | 25/25, 20/25 | 81 (54) | 16.44 / 47.22 |
| Main first revision | 35/36 | 0 | 18/18 | 35/17/1/1 | 35/35, 35/35 | 77 (52) | 16.48 / 59.39 |
| Main final | 36/36 | 0 | 18/18 | 36/16/1/1 | 36/36, 36/36 | 77 (52) | 21.04 / 68.71 |
| Holdout baseline | 10/12 | 1 | 5/6 | 11/7/0/0 | 11/11, 10/11 | 28 (18) | 25.01 / 1134.39 |
| Holdout final | 12/12 | 0 | 6/6 | 12/6/0/0 | 12/12, 12/12 | 28 (18) | 30.86 / 1137.82 |

Baseline errors included the weaker citation, an increase mistaken for
capacity, a release candidate, a dependency version, a nightly build
and a negated publication. The first revision missed an explicit
release-candidate query. The final 24 unanswered cases include simulated
rate limiting and timeout. Local times include storage and pacing.
The small holdout and synthetic sources limit generalization. The split
was fixed before work began. After an initial holdout run, additional
release tests outside the split exposed ambiguous versions and missed
announcement phrasing. Both splits were rerun unchanged after correction.
The holdout was reused, so a fresh external test is still needed.

A separate transport check reused the first 24 questions with only search
snippets available. Keyless full-text returned 19 HTTP successes and
mock Brave returned 23. Five keyless requests needed structured records
absent from this check. Brave rejected an undated officeholder result.
These figures measure route coverage and are excluded from the table.

Local QA passed 1,229 backend tests, seven existing offline benchmarks,
34 dashboard tests and Docker health, readiness and SQLite restart checks.

## Indexed search configuration

The production logs for 5230970 show four pre-retrieval refusals and one
full-text miss. The validator questions remain unknown. Public queries
first use applicable specialized APIs. A general request or missing fact
can use [Tavily Search](https://docs.tavily.com/documentation/api-reference/endpoint/search),
then optional [Brave Search](https://api-dashboard.search.brave.com/api-reference/web/search/post).
There is no Brave-only category. Keyless sources still work without either
key. Quotes, forecasts, job listings and broad web coverage generally need
an index. Neither index guarantees an answer. Bounty reviews stay separate.

Set these in the Railway **backend service** environment before startup.
Use the existing secret for TAVILY_API_KEY. Never paste secrets into commands,
client code, logs or tracked files. A local .env file alone is not loaded.

| Variable | Setting |
|---|---|
| TAVILY_API_KEY | Server secret. Blank disables Tavily. |
| BOUNTYSENSE_SEARCH_RPM | 6 |
| TAVILY_DAILY_LIMIT | 25 |
| TAVILY_MONTHLY_LIMIT | 750 |
| BRAVE_SEARCH_API_KEY | Optional server secret. Leave blank to avoid secondary charges. |

One basic Tavily POST at most per search, five results, about one credit
per completed call. No retries or generated answers. Reservations include
failures and persist in the SQLite quota table on the mounted volume.
UTC day and calendar month counters apply per database. Keep one replica.
A zero limit disables Tavily. Keep provider overages disabled and configure
separate account limits for Brave. A single request may use both providers.
Tavily has a ten-second total timeout within the shared 35-second deadline.
Only stable Tavily answers enter the 48-entry, 120-second process cache.
Search providers receive normalized public terms. Result URLs are never
fetched. Review source and snippet usage terms before serving.

For rollback, set either Tavily limit to 0 and restart. Leave Brave unset
for keyless operation. If necessary restore the last approved image with
the same volume and quotas. Do not clear usage counters.

## Reproduce the anonymous evaluation

Build the dashboard, then run in a clean shell. The 54 fixed questions
include a 12-question held-out subset. The run uses anonymous public APIs
through the combined app at six RPM, a temporary DB and a new output file.
Keep the file private. Review answers against the actual source and date,
then pass supported and wrong IDs as separate space-delimited lists using
`--verified` and `--wrong`. Use `--insufficient` for cited responses that
fall short of the requested fact. Unreviewed answers receive no credit.

```powershell
python -m scripts.general_evaluation review.log --subset all
python -m scripts.general_evaluation review.log --review --subset main
python -m scripts.general_evaluation review.log --review --subset holdout
```

A cited negative review counts as zero opportunities. The legacy
`python -m scripts.production_challenge` is also keyless.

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
on a result. A review may only cite exclusions. An uncited scan returns 404.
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
GitHub repository lookups, organization revisions and version requests,
otherwise 120 seconds. Country IDs for indicators are reused for ten
minutes. Live feeds and Brave results bypass the answer cache.
GitHub issue verification uses its separate SQLite freshness and quota
controls. Check the oldest timestamp, pending work and incomplete coverage.
The service is English-first, with constrained requests and no arbitrary
URL fetching. A source match alone cannot establish factual accuracy.
For example, [a published measurement](https://doi.org/10.1080/17538940902746082)
reports 7,088 km for the Nile, while [another reference](https://www.slsc.org/wp-content/uploads/2017/04/nileeducatorguide.pdf#page=14)
gives 6,650 km. Report the method and source where figures differ.

## Evidence and costs

On 30 December 2026 the local production challenge used anonymous live
providers. Results below include targeted reruns after evidence corrections.
See the JSON output for per-request timestamps and sources. These figures
exclude Railway network overhead and do not predict evaluator scores.

| Frozen 40 questions | 55c121d | Corrected |
|---|---:|---:|
| Relevant cited answers | 18 | 35 |
| HTTP 200 / 404 / 422 / 504 | 20 / 6 / 14 / 0 | 37 / 1 / 0 / 2 |
| Pre-retrieval unsupported / upstream timeout | 12 / 0 | 0 / 2 |
| Median / nearest-rank P95 in ms | 714.5 / 2755 | 926.5 / 8337 |
| Successful response shape, HTTPS links and sentence length | 20/20 | 37/37 |
| Direct briefs with substantive answers | 14 | 35 |

The corrected full pass returned 34 factual answers. The table replaces
case 31 with its fixed count and cases 33 to 37 with the final publication
and news rerun. Both GDELT calls timed out again. The invention question
lacked a verified attribution. Neither opportunity search yielded a
qualifying lead. The baseline also omitted the city name in one capital
answer. All three controls were refused in both runs.

Separate five-request reproduction improved from two facts to four,
plus a cited exclusion report for Python. Checked sources included the
[Microsoft revision](https://en.wikipedia.org/w/index.php?oldid=1393851535),
[DNS revision](https://en.wikipedia.org/w/index.php?oldid=1393871993),
[Kenya population](https://api.worldbank.org/v2/country/KEN/indicator/SP.POP.TOTL?date=2022&format=json),
[USGS event](https://earthquake.usgs.gov/earthquakes/eventpage/aka2026zvjnnz)
and [Flask release](https://github.com/pallets/flask/releases/tag/3.1.3).
Feeds, versions and availability change. Recheck before relying on them.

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

## Verify an approved Railway deployment in Windows PowerShell 5.1

Keep the [Railway volume and launcher settings](deployment-readiness.md#railway-persistent-sqlite-phase-14192).
One replica uses two CPUs and 1 GB, /data mounted, RAILWAY_RUN_UID=0
for volume setup only, application UID 10001, BOUNTYSENSE_DB=/data/bountysense/public.sqlite3,
BOUNTYSENSE_BIND=0.0.0.0 and Railway's PORT. Set BOUNTYSENSE_HOSTS to
`loving-magic-production.up.railway.app,healthcheck.railway.app,localhost,127.0.0.1`.
Keep BOUNTYSENSE_SEARCH_RPM=6, BOUNTYSENSE_CHECKS=4, BOUNTYSENSE_PAGES=2,
BOUNTYSENSE_TTL=600. Leave docs, diagnostics and schema adoption off.
Confirm the active commit from the linked Railway service. Health and
readiness alone cannot verify the deployed revision or credential validity.

```powershell
.\scripts\verify_miner.ps1
railway status
railway deployment list --environment production --limit 3
$base = 'https://loving-magic-production.up.railway.app'
Invoke-RestMethod "$base/health"
Invoke-RestMethod "$base/ready"
Invoke-RestMethod 'https://devnode.telegraphprotocol.com/api/miners/7843/validation' | ConvertTo-Json -Depth 6
```

Only after separate spending approval, wait for a quiet rolling minute.
The check records individual 404 and 422 responses and continues up to the
approved count. It stops on provider limits, authentication failures and
other errors. Honor Retry-After. Add `-Review` to grade each citation and
fact manually. HTTP success alone leaves an answer unreviewed. The script
never triggers validation.

```powershell
$since = [DateTime]::UtcNow.AddSeconds(-5).ToString('yyyy-MM-ddTHH:mm:ssZ')
.\scripts\verify_miner.ps1 -AllowMetered -Group Regression -Count 5 -Review -ExportReport
$until = [DateTime]::UtcNow.AddSeconds(1).ToString('yyyy-MM-ddTHH:mm:ssZ')
railway logs --environment production --since $since --until $until --filter miner_request --json
```

By default the script only checks health and readiness. Use a PowerShell
host where the reviewed script is permitted. `-ExportReport` writes UTF-8
JSON outside the repository with group, case, UTC, latency, status, ID
and grade. For a separately approved second group confirm remaining
credits and a quiet rolling minute. Each invocation can incur up to five
searches per configured index. Never retry uncertain deliveries automatically.

```powershell
.\scripts\verify_miner.ps1 -AllowMetered -Group Independent -Count 5 -Review -ExportReport
```

Verify each fact, date and citation. Record incorrect, insufficient,
unreviewed and unanswered cases separately. Stop rollout on unsafe output,
quota anomalies, storage failures or quality regression. Roll back as
above, recheck health, readiness and quota persistence, and retain redacted
evidence.

Check provider, fallback, tavily_attempted, tavily_status and cache_hit
by request ID. The retrieval object separates per-provider HTTP status,
returned and normalized results, evaluated sentences, rejection counts
and accepted source counts. It omits queries, snippets and URLs.
Count attempts as a conservative credit estimate and
reconcile with the provider dashboard. A cooldown can follow authentication,
quota or rate errors. A budget refusal occurs before a paid call.

Use [timestamped service logs](https://docs.railway.com/cli/logs) in a
private terminal. Correlate each ID, status, route, fallback if present,
upstream flag and elapsed time. Allow the rolling window to clear before
sandbox checks. The documented dashboard validation POST previously
returned 405. Verify the dashboard result directly.

## Registration and MCP evidence

1. Confirm CI, reviewed revision and separately approved deployment. Verify
   HTTPS health, readiness and the actual POST on
   `https://loving-magic-production.up.railway.app/miner/v1/search`.
   Test independently with fresh supported, ambiguous and failure inputs.
2. Recheck [canonical intent](https://devnode.telegraphprotocol.com/engine/v1/intents/WEB_SEARCH_GENERAL)
   and [slug lookup](https://devnode.telegraphprotocol.com/engine/validator/v1/miners/bountysense-dev-research-g543).
   Confirm that the slug belongs to the existing ID before any owner action.
3. In [Earn](https://anjoman.ai/dashboard/earn) use the descriptor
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
   handling before revalidation. If the node cannot respect that budget,
   pause the update. Keep public and upstream protections enabled.
4. For [registration 7843](https://anjoman.ai/docs/miners/miner-registration),
   require fresh production evidence and compatible pacing before any
   resubmission. After explicit approval use the owner updateMiner flow per
   [validation rules](https://anjoman.ai/docs/miners/miner-validation).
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

See [Windows MCP setup](telegraph-mcp.md) and [demo and submission drafts](submission-drafts.md). All external actions
and approvals remain with the operator.
