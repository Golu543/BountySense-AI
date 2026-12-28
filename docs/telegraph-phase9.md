# Phase 9 | Local search reliability and evidence, v0.8.0

This is the historical Phase 9 evaluation. See [Phase 9.1](telegraph-phase91.md)
for the current storage migration, diagnostics controls, pagination, scoring
and corrected benchmark checks before running the commands below.

On 27 December 2026 the original
176 tests passed and the Phase 8 benchmark matched all 38 expected outcomes.
After the changes 198 tests passed, including fresh interpreter restart,
schema migration, quota contention, stale evidence, malformed timelines and
false offer tests. No new dependency is needed.

## Reproduction in Windows PowerShell

Use Python 3.13 and the existing backend/requirements-api-v4.txt environment.
The first four commands use only local fixtures.

```powershell
.\venv\Scripts\python.exe -m pytest -q
.\venv\Scripts\python.exe -m pytest backend/tests/test_phase9.py -q
.\venv\Scripts\python.exe -m scripts.phase8_benchmark
.\venv\Scripts\python.exe -m scripts.phase9_benchmark
```

For the six public metadata requests and the local app, run separately.

```powershell
.\venv\Scripts\python.exe -m scripts.phase9_benchmark --live
$env:BOUNTYSENSE_CHECKS = '4'
$env:BOUNTYSENSE_PAGES = '2'
$env:BOUNTYSENSE_TTL = '600'
.\venv\Scripts\python.exe -m uvicorn backend.app.api.miner:app --host 127.0.0.1 --port 8002 --workers 1 --no-access-log
```

In a second shell, the POST makes real public GitHub reads. For the restart
check, restart uvicorn with the same database and repeat within the TTL.
Observe reported cooldowns before requesting more work.

```powershell
$base = 'http://127.0.0.1:8002'
Invoke-RestMethod "$base/ready"
$body = @{query='Find open-source bounties above $50'} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "$base/miner/v1/search" -ContentType 'application/json' -Body $body -TimeoutSec 45 | ConvertTo-Json -Depth 5
Invoke-RestMethod "$base/diagnostics" | ConvertTo-Json -Depth 6
```

## State, limits and privacy

- The Miner persists discovery pages, timeline audits, unfinished page one,
  query cursors and board records. A cursor is specific to normalized filters
  and pagination settings. Clients submitting equivalent filters share progress.
  Page results are not a cumulative shortlist. Issue identity, revision and
  relevant evidence fields determine reuse. Reward and competition filters
  are reapplied. Later revisions invalidate overlapping search pages. Deleted
  or changed issues can still appear until refresh.
- Default local state is .bountysense/public.sqlite3. BOUNTYSENSE_DB can point
  to a dedicated private local SQLite file. Keep it out of Git, cloud sync and
  public file servers. This unencrypted cache contains public issue and comment
  text. It uses hashed lookup keys, omits raw prompts and auth headers and
  stores author presence instead of logins. Hashed keys are not anonymization.
  Diagnostics omit queries, bodies, URLs and credentials. Never turn on raw
  HTTP debug logs with credentials present.
- Schema initialization and migration run transactionally. Schema v2 drops
  disposable v1 snapshots to minimize retained fields, keeping quota and
  history rows. Unknown schema versions fail closed. Up to 160 cache rows,
  4 MB per record, 32 MB aggregate JSON payload. SQLite indexes, free pages
  and journal can add overhead. History holds up to 1,000 issue checks and
  prunes entries older than seven days on load. TTL is 1–3600 seconds.
- A process semaphore rejects overlapping scans. A 55-second SQLite lease
  serializes Miner scans across local processes and recovers after crashes.
  Transactions are short and never held during HTTP. A single local worker is
  recommended. SQLite and parsing remain synchronous, so pressure-test before
  production. The Miner endpoint uses a 35-second total async timeout.
- For each scan allow up to three discovery calls, 1–10 timeline reads, one
  optional board lookup and one shared transient 5xx retry. Default four
  timeline pages, two per issue maximum. Use 1–3 discovery pages over repeat
  requests. Incomplete evidence never enters ranked leads. No promise that
  large backlogs will finish before TTL expiry.
- Miner and v1/v2 FastAPI GitHub reads share separate search/core balances,
  reservations and reset times. Primary exhaustion pauses the affected
  resource. Secondary or unclassified denials pause both with exponential
  cooldowns from 60 to 960 seconds, honoring longer Retry-After values.
  Completed or cached work survives partial quota failures. No search stream
  available returns 503. See [GitHub guidance](https://docs.github.com/en/rest/using-the-rest-api/best-practices-for-using-the-rest-api).
  Standalone older CLI utilities do not use this manager. Optional GITHUB_TOKEN
  comes from the process environment. Use a public-only read token. No
  token was configured for this evaluation.
- GET /diagnostics reports process-local counters, last successful sample,
  persisted quota state and local public-host wait times. GET /ready reports
  degraded when only one GitHub bucket is blocked, 503 if both are blocked.
  Neither endpoint proves external reachability. Keep diagnostics local.
  Responses include X-Request-ID and Server-Timing. Failures have stable error
  codes. [Earlier API and provider details](telegraph-phase8.md) still apply.

## Evidence and ranking

The previous third stream often repeated generic mentions. The additional
stream now targets recently created unassigned reward titles, or reward text
with the requested skill. Bounty labels and title terms remain. Repository
diversity and explicit statements get first consideration. The classifier
separates assigned, expired, restricted, unpaid, ambiguous, reposted, conflicting,
uncited and incomplete cases. Requests and conditional funding do not prove
offers. Status and raw exclusion reason remain visible.

Evidence is a complete review with an attributable, consistent repository
statement. Priority separately adds role weight (35–45), up to 20 points for
skill/language text matches, up to 30 for lower observed competition and
10 for updates within a week or 5 within 30 days. Two open linked PRs or
three proposal signals flag high competition. Low competition requires zero
observed signals. This cannot establish assignment eligibility, win odds,
settlement or difficulty. Beginner labels are the only complexity proxy.
Repository-wide activity was not inferred from one issue.

The [GitHub Contents API](https://docs.github.com/en/rest/repos/contents)
supports a limited secondary check. For a qualifying reference to BOUNTIES.md
inspect at most one repository's root file, matching exact task names under
a currently-open heading. This narrow Markdown parser omits ambiguous headings
and conflicting duplicates. Board matches are separate from recommendations.
Skill, beginner and low-competition searches skip this extra lookup.
The [Expensify policy](https://github.com/Expensify/App/blob/main/contributingGuides/CONTRIBUTING.md)
has separate hiring/payment terms. Its six open Help Wanted issues were all
assigned in the inspected snapshot. No scraping adapter was added for Algora
because a suitable documented public feed and usage conditions were not
verified.

## Measurements on 27 December 2026

**Live GitHub via local ASGI, final schema, two clean processes.** The broad
above-$50 query returned HTTP 200 with partial coverage on both calls.

| Run | Issues | Complete | Pending | Search calls | Core calls | Time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Cold | 77 | 3 | 40 | 3 | 5 | 6492.7 ms |
| Restart | 77 | 6 | 37 | 0 | 4 | 2541.2 ms |

The second run reused 8 of 48 cache probes (16.7%, including pending work
as misses) and all three discovery pages. Across both calls 12 API reads
including board and search divided by six complete reviews gave 2.0 reads
per completion. One of seven attempted issues remained incomplete (14.3%).
Two of eight individual timeline pages lacked complete evidence (25%).
Zero 403/429 responses in this pair. No estimated population reliability
from two samples. The earlier Python above-$100 run found 75 unique issues,
10 complete, 29 pending after resumption and zero qualified leads.

There were 23 possible reposts in the broad sample. The [Lateralus board](https://github.com/bad-antics/lateralus-lang/blob/main/BOUNTIES.md)
advertised [rosetta-20](https://github.com/bad-antics/lateralus-lang/issues/3051)
for $150, [lsp-hover-signatures](https://github.com/bad-antics/lateralus-lang/issues/3063)
for $300 and [package-registry-mvp](https://github.com/bad-antics/lateralus-lang/issues/3060)
for $400. Manual name/amount comparison matched 3/3. Contributor claims were
already present, so no new availability, payout or eligibility was established.
[Lux #94](https://github.com/Spectral-Finance/lux/issues/94) listed a budget
without sufficient qualifying commitment. Live ranked precision is undefined
with zero positive leads. Live recall is unknown without exhaustive labels.

**Separate offline reference set.** scripts/phase9_benchmark.py has 36
new prompts checked for exact overlap with Phase 8, ten synthetic issues and
independently specified outcome labels. This is an internal regression set,
not third-party evaluation. Mock transports never use a GitHub token. The
suite runs through local ASGI with temporary persistent storage. It scores
expected facts, single-lead cardinality, source inclusion and negative status.
A synthetic citation match does not test real link reachability.

- HTTP 200 coverage 27/36 (75%), 18 relevant positives, nine empty reviews,
  two missing records and seven unsupported prompts. All 36 decisions matched.
  Query-level precision and recall 18/18 each, expected citations 18/18.
- Median 5.60 ms, nearest-rank p95 71.77 ms, maximum observed retrieval age
  1.04 seconds. Timestamps have second precision and do not date publication.
- Cache probes 20/59 hits, 39 simulated reads for four completed checks,
  one of five timeline pages incomplete. The mixed workload includes queries
  with no eligible issues. It is not a live throughput estimate.

**Six bounded live metadata queries.** Manually checked Nairobi, Oslo, Lisbon,
Lima and the publisher descriptions of requests and pandas. All six facts
and corresponding country/project references matched. Median 997.19 ms,
p95 1298.32 ms, max retrieval age 0.75 seconds. This is a small convenience
sample of capitals and packages. No inference about open-ended web coverage.

## Telegraph decision

The [live intent](https://devnode.telegraphprotocol.com/engine/v1/intents/WEB_SEARCH_GENERAL)
remains judgment v3 with required string query, written answer, source list
and single-sentence brief up to 80 characters. WEB_SEARCH_GENERAL is the
closest mixed search candidate reviewed. No GitHub/bounty-specific canonical
name appeared. ACADEMIC_SEARCH_GENERAL is narrower and would require separate
validation. Unsupported inputs return 422. Missing records return 404.
[Validation](https://anjoman.ai/docs/miners/miner-validation) counts HTTP errors
as unanswered, allows at most 40% unanswered, requires at least 60% graded
passes and waits up to 90 seconds. A 200 empty review need not score well.

The [draft](../config/telegraph-miner.draft.yaml) matches the local POST,
required body parameter and intent under the [documented YAML subset](https://anjoman.ai/docs/miners/yaml-config).
It still contains placeholders. No official dispatcher validation. Before
[registration](https://anjoman.ai/docs/miners/miner-registration), separately
authorize public hosting, operator identity, unique slug, canonical check,
hosted YAML hash, fee address, price, gas and bond. [Mission 09](https://github.com/telegraphprotocol/bounties/issues/197)
and the [Part 2 rules](https://anjoman.ai/dashboard/hackathon/season-2/part-2/rules)
require independently callable evidence, real MCP use and separate quality
review. No registration, payment, deployment or submission occurred.

Next test a held-out, independently adjudicated sample across multiple dates,
verify board status against maintainer statements and merged PRs and measure
recall under a fixed hourly quota before extending provider coverage.
