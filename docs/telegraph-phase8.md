# Phase 8 | BountySense 0.7.0 local evaluation

## Reproduce

Use Python 3.13, the existing venv and backend/requirements-api-v4.txt.
These commands require no new packages. The first two are offline.

```powershell
.\venv\Scripts\python.exe -m pytest -q
.\venv\Scripts\python.exe -m scripts.phase8_benchmark
.\venv\Scripts\python.exe -m uvicorn backend.app.api.miner:app --host 127.0.0.1 --port 8002 --workers 1
```

In a second shell, each POST can read public APIs. Never submit secrets.
Use the [Phase 7 guide](telegraph-phase7.md) for the legacy routes and filters.

```powershell
$body = @{query='Find open-source Python bounties above $100'} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8002/miner/v1/search' -ContentType 'application/json' -Body $body -TimeoutSec 45 | ConvertTo-Json -Depth 5
```

## Independent checks and changes

Rechecked 27 Dec 2026. The baseline suite passed 149 tests. One local VS Code
agent-host diagnostic matched the previous session-runtime failure. Node
24.11.1 and npm 11.6.2 launched the pinned 2.4.4 server using the Phase 6
probe, negotiated 2025-06-18, listed eight tools and read the free intent
metadata (32 miners). This does not verify the editor session or ranking.
The [public contract](https://devnode.telegraphprotocol.com/engine/v1/intents/WEB_SEARCH_GENERAL)
still has v3 required string query, string answer, list sources and string brief
(one sentence up to 80 characters). No paid asks were made.

The old scan could repeat page one indefinitely. Its timeline cache trusted
an update time and comment count even when content or author differed.
A second search could observe a newer issue while another query retained
old results. The new key includes evidence-bearing fields and newer revisions
invalidate overlapping pages. Freshness is bounded, not instant. Deletions
or upstream indexing delays can still affect a sample.

The original matching rules could count owner requests as offers, miss
multiline rewards and trailing USD, and miss units beyond the saved excerpt.
The Miner now normalizes these formats and holds requests, examples, negative
payment signals and ambiguous units. Original issue/comment citations and
role, completeness, conflict and ranking gates still apply. The normalizer is
specific to the Miner. The v1/v2 workflows are unchanged. A valid signal is
only a reason to inspect a task. Statements may be misleading, and heuristics
may reject genuine offers. No false-negative rate for the live corpus is known.

## Bounded operation

- The app uses three GitHub streams (label, title or skill text, plus body,
  reward or beginner label), up to 30 items each. Deduplicate by issue ID,
  favor repository statements and manageable timelines, then diversify repos.
- Configure BOUNTYSENSE_CHECKS (1 to 10, default 4 timeline page reads)
  and BOUNTYSENSE_PAGES (1 to 3, default 2 search pages per stream across calls).
  Each POST can use up to three search reads, the timeline budget and one
  shared transient 502/503/504 retry. Respect cooldowns and never retry a
  denial automatically. Search and timeline pages share a 96-entry LRU.
- Repeat identical normalized filters within 120 seconds. Pending work and
  the second timeline page have priority. A per-filter cursor advances only
  after that work finishes. Up to 32 cursor states skip previously seen
  issue revisions. The answer describes one page, not accumulated leads.
  A second timeline page still marked more stays incomplete. Cache eviction,
  changing search order and restarting the process can repeat or miss work.
  Clients sharing the same filters share progress. There is no user session.
- One process-wide scan slot also protects legacy scans. The outer async
  deadline is 35 seconds. A busy scan returns 429. Public metadata reads
  are capped at 4 MB decoded, 8 seconds per operation (20 for Crossref),
  with 48 cached answers for 120 seconds. Provider requests are spaced at
  least 1.1 seconds per host with cooldown on denial. 404 means no matching
  record, 422 unsupported or conflicting, 502 malformed/unavailable, 503
  cooldown and 504 timeout. The readiness check remains conservative during
  GitHub cooldown even though other hosts can work. No cross-process quotas.
- Only normalized topic or project terms are sent to fixed hosts. The
  sensitive-term check is a heuristic. Enforce access controls, body limits,
  secret filtering and log redaction before allowing third-party traffic.

## Source selection

Routes use explicit patterns. A GitHub failure never becomes a different
provider's answer. Unsupported prompts are rejected.

| Example | Evidence and limits |
| --- | --- |
| Find FastAPI opportunities with low competition | Public GitHub issues. Competition is observed activity only. |
| Describe Python package httpx | [PyPI project JSON](https://docs.pypi.org/api/json/), exact normalized package and publisher summary. No code execution. |
| Latest version of FastAPI on PyPI | Same endpoint. Repository-reported non-yanked version at retrieval. |
| Capital of India | [World Bank country metadata](https://datahelpdesk.worldbank.org/knowledgebase/articles/898590-country-api-queries), exact country name or code. The answer attributes the capital to this dataset. |
| Find papers on graph neural networks | [Crossref works](https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication/), title terms, restricted record types and distinct DOI citations. Reject conflicting titles for one DOI. No conclusions about findings or peer review. |

Wikimedia needs an appropriate [identifying user agent](https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_User-Agent_Policy)
and a disambiguation and attribution policy. [OpenAlex](https://help.openalex.org/api/authentication/)
shares anonymous allowance across the network. Neither was enabled. RSS/Atom
feeds cover a publisher's selected items. No feed was configured without
topic-specific validation, rights review and an event freshness policy.
Prices, breaking news, weather, broad comparisons and arbitrary web searches
remain unsupported. A retrieval timestamp is not a publication date.

## Measured evidence

**Live public data, 27 December 2026 UTC.** Pre-change Python search found
48 issues, 20 possible reposts and 14 pending. A [non-role $10 mention](https://github.com/bad-antics/lateralus-lang/issues/3070)
did not qualify. An [incomplete timeline](https://github.com/Scottcjn/rustchain-bounties/issues/13949)
showed 35 of 112 comments plus negative evidence. The [TypeScript sample](https://github.com/iii123iii/Crystal-PDF/issues/3)
included a $100 non-role mention with 31 of 88 comments. These are observed
rejection examples, not judgments about the issuers.

After diversification, Python above $100 yielded 54 distinct sampled issues,
four complete checks and 17 pending. TypeScript $50 to $500 yielded 77,
three complete and 31 pending. Both returned zero qualifying leads. These
samples changed over time, so their counts do not prove recall gains. A
separate Python run at 07:14 UTC went from 4 to 8 complete and 17 to 13 pending
in 6.57 and 4.15 seconds. The next call returned 503 after 2.02 seconds and
the run stopped. No rate-limit bypass. No payment was verified.

World Bank returned New Delhi for India. PyPI returned FastAPI 0.168.5 and
httpx 0.29.0 at the time of measurement. The first Crossref lookup timed out.
A diagnostic took 14.9 seconds. With the bounded timeout adjusted, the local
API returned [one DOI](https://doi.org/10.1038/s43586-024-00304-8) and
[a second DOI](https://doi.org/10.1145/3566097.3568345) for graph neural networks.
These are local ASGI calls against real upstreams, not network scoring.

**Offline synthetic benchmark.** The 38 prompts and expected outcomes in
scripts/phase8_benchmark.py are separate from the application. Expected facts
derive from seven tasks with explicit role, amount, activity and conflict
evidence, fixed country and package records, and paper titles with distractors.
Invalid requests and missing records are negative controls. A first run exposed
a labeling mistake. The $90 Django fixture is a Python task below $100, so
the expected outcome was corrected. This is a developer-authored regression
set, not an external blind test.

Each case starts cold, invokes ASGI with mocked HTTP and checks category,
status, expected fact, exact expected evidence URL, URL uniqueness and GitHub
uncertainty wording. A positive is a lead or a factual record. A negative is
an empty review, missing record or unsupported request. A wrong positive fact
is tracked by relevance and evidence checks separately from binary detection.

| Measurement | Recorded run |
| --- | --- |
| Correct routing | 38/38 |
| HTTP 200 coverage | 27/38 (71.1%), including eight honest empty samples |
| Positive answers | 19/38 (50%) |
| Unsupported / missing | 9/38 (23.7%) / 2/38 (5.3%) |
| Expected fact / expected citation / evidence checks | 19/19 each |
| False positive / false negative | 0/19 each |
| Median / p95 local ASGI | 2.0 / 6.4 ms |

Synthetic URL matching does not check real link availability. Matching the
expected phrase is only a relevance proxy. No LLM or human preference grading
was performed. Do not extrapolate offline milliseconds to network latency.

## Draft and next gates

[Draft YAML](../config/telegraph-miner.draft.yaml) uses JSON flow syntax
valid in YAML 1.2. The offline test checks the documented field subset,
endpoint mapping, OpenAPI contract and intentional placeholders against
[the YAML guide](https://anjoman.ai/docs/miners/yaml-config). There was no
official schema submission. Replace the reserved .invalid origin, operator
name and slug only in a future authorized phase. Registration ID is unassigned.
Hosting URL, exact-byte hash, fee address, price, network and registration
transaction are intentionally unset outside YAML. See [Phase 6](telegraph-phase6.md).

[Validation](https://anjoman.ai/docs/miners/miner-validation) counts HTTP
errors as unanswered. At most 40% may go unanswered and at least 60% of graded
questions must pass. This narrow catalogue may fail general questions.
Before registration, obtain an independent unseen query set and manual
evidence review, measure live availability under quota, address unsupported
domains and test the actual dispatcher. No public hosting or registration
was attempted.
