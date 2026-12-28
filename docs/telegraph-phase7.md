# Phase 7 | Local BountySense Miner

The opt-in v0.6.0 host serves a public GitHub bounty specialist. Run a single
worker locally from the repository root in Windows PowerShell with the existing
Python 3.13 venv and backend/requirements-api-v4.txt dependencies.

```powershell
.\venv\Scripts\python.exe -m pytest -q
.\venv\Scripts\python.exe -m pytest backend/tests/test_miner.py -q
.\venv\Scripts\python.exe -m uvicorn backend.app.api.miner:app --host 127.0.0.1 --port 8002 --workers 1
```

The tests use synthetic GitHub and MCP responses. The following commands in a
second shell use real public GitHub reads for search. No account is required.

```powershell
$base = "http://127.0.0.1:8002"
Invoke-RestMethod "$base/health"
Invoke-RestMethod "$base/ready"
$body = @{query='Find Python bounties above $100.'} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "$base/miner/v1/search" -ContentType 'application/json' -Body $body -TimeoutSec 45 | ConvertTo-Json -Depth 5
```

GET /health reports the inherited v0.5.0 application liveness. GET /ready
reports the Miner version and checks local cooldown without spending GitHub
quota. It does not probe upstream reachability. GET /v1/demo, POST /v1/search
and POST /v2/search remain available. The original app entry points are unchanged.

## Contract and routing

The [live node contract](https://devnode.telegraphprotocol.com/engine/v1/intents/WEB_SEARCH_GENERAL)
checked on 27 December 2026 lists request and response version 3, active judgment
classification, and a single required string parameter. The
[YAML parameter rules](https://anjoman.ai/docs/miners/yaml-config) allow selecting
the upstream transport. This implementation uses params.body.required and
POST JSON. An eventual node registration must declare that mapping. A client
calling the local endpoint sends the following body directly.

```json
{"query":"Find TypeScript bounties between $50 and $500."}
```

Success contains only answer (written string), sources (ordered list of URLs)
and brief (one plain sentence, at most 80 characters). Bracketed reference
numbers index sources starting at one. Issue and comment links identify
repository statements. Excluded examples can also have citations even if
the shortlist is empty. A totally empty sample has no sources.

Errors use an error object containing code and message. Expect 422 for invalid
or unsupported input, 429 for a busy worker, 502 for upstream failure or malformed
data, 503 for GitHub denial or cooldown and 504 for a timeout. Observe Retry-After.
The handler records status and error category without logging raw requests,
upstream bodies, or exception text. Keep query data in JSON and disable sensitive
request logging at any proxy.

## Supported interpretation

The deterministic grammar in services/miner_query.py accepts one target
(bounty, issue or opportunity), up to one supported language and one skill.
Only bounty searches may omit both. Input is limited to 400 characters.
Languages include Python, JavaScript, TypeScript, Go, Rust, Java, PHP and Ruby.
Skills include React, FastAPI, Django, pytest, Vue, Node.js and Flask.
Unknown words, negated requirements and multiple conflicting bounds fail closed.
There is no LLM, exchange-rate conversion or arbitrary GitHub query forwarding.

| Query | Interpretation |
| --- | --- |
| Find Python bounties above $100. | Python repository, minimum $100.01 |
| Find beginner-friendly React issues. | React in title/body and an explicit beginner label |
| Find FastAPI opportunities with low competition. | FastAPI in title/body, zero observed open linked PRs and proposal signals |
| Find TypeScript bounties between $50 and $500. | TypeScript repository, both endpoints inclusive |

Reward defaults span $0.01 through $100000. Bare numeric bounds are interpreted
as USD. Difficulty labels and observed activity are proxies. GitHub repository
language does not prove implementation language. Conflicting supported language
tags in square brackets or language labels are screened. Untagged work remains
uncertain.

## Execution and evidence

1. The FastAPI host validates the body and shares the existing scan semaphore.
   One active scan per process, a 35-second async deadline, 4-second connect
   and 8-second HTTP operation timeouts bound normal requests.
2. BountyProvider translates to filters. GitHub uses unauthenticated public
   searches, interleaves label and text streams plus a beginner stream when
   applicable, and samples up to 30 issues per stream. IDs deduplicate hits.
   Known mirrors, explicit repost markers and original-issue references are
   screened heuristically. Near-duplicate text can still slip through.
3. Existing verify.audit and rank.evaluate apply the original evidence gates.
   Repository diversity comes before revisiting another issue in the same repo.
   A title or untrusted mention alone never establishes an offer. Only complete
   reviews with qualifying, attributable repository statements and consistent
   amounts can become leads. Unexplained parenthesized currency codes are held.
   Neither payment nor eligibility is verified. The answer includes up to five
   leads and two cited exclusions, plus aggregate rejection counts.
4. A 96-entry in-process LRU caches discovery and reviewed timelines for 120
   seconds. Timeline keys include issue identity, update time, comment count
   and URL. Filters are reapplied to cached audits. Each call spends at most
   four new timeline page reads. Repeat while fresh to resume a second page
   or advance pending issues. Two pages of 100 per issue is a hard ceiling.
   The oldest contributing timestamp, incomplete flags and pending counts help
   distinguish sampled zero from exhaustive absence. Search pages do not advance.
5. GitHub cooldown follows [rate limit guidance](https://docs.github.com/en/rest/using-the-rest-api/best-practices-for-using-the-rest-api).
   Denials without usable timing default to 60 seconds. There is no automatic
   retry loop. The Miner cooldown is process-local and independent of legacy
   API quota usage. Use shared quota accounting before scaling.

## Evaluation record

Local ASGI calls with live unauthenticated GitHub reads, 27 December 2026,
07:00 UTC. These were four cold searches in one process. All returned 200 with
partial coverage. This is a historical sample, not a benchmark or a Telegraph
network invocation.

| Query above | Unique issues | Complete checks | Pending | Leads |
| --- | ---: | ---: | ---: | ---: |
| Python | 47 | 3 | 14 | 0 |
| React | 89 | 4 | 28 | 0 |
| FastAPI | 35 | 1 | 26 | 0 |
| TypeScript | 59 | 2 | 16 | 0 |

An earlier run surfaced [a Python task](https://github.com/weilixiong/TentOfTrials/issues/1)
under the TypeScript repository filter. Its title explicitly named Python and
its amount had an unexplained LT suffix. The final implementation screens both
conditions. Positive matches, conflicting statements, pagination, cooldown,
malformed responses and fallback behavior are tested with synthetic fixtures.
The positive fixtures do not demonstrate actual paid opportunities.

## General coverage and release gates

[Mission 09](https://github.com/telegraphprotocol/bounties/issues/197) includes
employment research. A GitHub-only service cannot reliably answer broad
current-events or price questions such as the Fed and Bitcoin examples from
the Phase 6 MCP lookup. They receive 422. Under
[validation rules](https://anjoman.ai/docs/miners/miner-validation), HTTP failures
count as unanswered. More than 40% unanswered fails, and at least 60% of graded
questions must pass. The hidden question mix and actual score are unknown.

services/telegraph.SearchProvider defines async search(query) returning SearchAnswer
and retry_after in seconds. A later router can select an independently evaluated
general provider for clearly out-of-domain queries. Keep its own citations,
limits, timeout and freshness policy. Never reinterpret invalid filters or
GitHub outages as general searches. No fallback is installed.

Before public use, isolate the Miner route behind HTTPS, add ingress size and
client quotas, shared rate state, telemetry and independent blind evaluations.
Measure freshness, precision, citation validity, task relevance, latency and cost.
Validate the YAML and endpoint mapping on the actual node under separate
authorization. Follow [Phase 6 registration and evidence gates](telegraph-phase6.md).
There is no deployment, transaction, registration or live evaluation claim.
