# Phase 10.2 | Public GitHub evaluation

**2026-12-27 UTC · v0.9.0**

The local application completed two comparable six-profile passes and one
additional Python scan. Reusing the same temporary SQLite file increased
complete reviews from 13 to 23 across the two passes. No candidate qualified.
The results support demonstrating recovery and explaining exclusions.
They do not establish live positive precision, recall or payout reliability.

## Reproduction

Use the existing virtual environment from the repository root. The first
two commands opt into anonymous public GitHub GETs. Run them separately
when quota permits. Each creates a fresh temporary directory, clears the
GitHub credential for the run, and discards the database on exit.

```powershell
venv\Scripts\python.exe -B -u -m scripts.phase102_live
venv\Scripts\python.exe -B -u -m scripts.phase102_live --focused
```

The default run uses the six profiles from `scripts.phase10_live.CASES`
and the real FastAPI app through HTTPX ASGI transport. Each pass creates
a fresh GitHub client against the same database. The measurement subclass
records selected numeric issue IDs, repositories, search and evidence cache
lookups and successfully read timeline pages. It delegates decisions to the
existing engine. No changes to the backend, ranking or payment gates.

Settings remained one discovery page per stream, 30 hits per stream,
three streams, four timeline reads per profile, 100 events per page,
diversification enabled and a 600-second TTL. The engine retains its
existing timeout, response-size, quota and retry safeguards. At most
three passes run. After the first pass the harness stops before starting
another profile once 32 core calls have been consumed or reported core
quota falls below 21. One scan can finish above that threshold. This is
an evaluation allocation, leaving room for evidence and contract checks.

The focused run starts Uvicorn on an ephemeral loopback port, repeats
the React profile up to four times, checks Telegraph and stops the server.
It then substitutes only repository-specific search terms for two controls.
Results and timing vary with public activity, network and quota.

## Comparable results

The [historical figures](telegraph-phase10.md) are query occurrences.
An issue matching two profiles counts twice. Repeated passes are snapshots
of the same sample and must not be added together. The historical log did
not record global unique IDs or a global repository union.

|Measure|Historical development sample|Live pass 1|Live pass 2|
|---|---:|---:|---:|
|Occurrences|329|327|327|
|Unique issue IDs|Unknown|306|306|
|Unique repositories|Unknown|126|126|
|Early exclusions|251|250|250|
|Pending|59|58|45|
|Incomplete reviews|6|6|9|
|Verified and held|13|13|23|
|Ranked|0|0|0|
|Verified / occurrences|3.95%|3.98%|7.03%|
|Search / core GETs|18 / 19¹|18 / 19|0 / 12|
|Evidence cache hits / lookups|Unknown|0 / 95|38 / 95|
|Median / P95 seconds|5.76 / 6.94¹|6.213 / 8.633|1.682 / 5.592|

¹ Historical latency and calls use the six reported rows with the replacement
TypeScript sample. Its earlier truncated attempt used another 1/1 GETs.
The old harness timed a direct service call. The new timings include local
ASGI handling. P95 uses nearest rank, hence the maximum for six observations.
The new run waited about 41 seconds between FastAPI and TypeScript and
another 27.7 seconds before the separate Telegraph check. Quota waits are
excluded from request latencies. All discovery streams indicated more pages.
The datasets, times and harnesses differ. No speed or recall improvement
over the historical version can be inferred.

### Per-profile measurements

Pass 1 started at 13:24:12 UTC. Pass 2 started at 13:25:31 UTC.
In each triple, the positions are pending / incomplete / verified held.
Every row had zero ranked. Each first pass used three search GETs. All
second-pass searches came from SQLite.

|Profile|Issues / repos|Filtered|Pass 1|Pass 2|Core GETs 1 / 2|Seconds 1 / 2|
|---|---:|---:|---:|---:|---:|---:|
|Python above $100|75 / 11|29|42 / 0 / 4|37 / 0 / 9|4 / 4|7.796 / 3.019|
|React beginner|58 / 40|46|8 / 0 / 4|4 / 2 / 6|4 / 4|7.204 / 5.592|
|FastAPI low competition|30 / 13|26|0 / 4 / 0|0 / 4 / 0|4 / 0|5.222 / 0.160|
|TypeScript $50–500|44 / 37|32|8 / 1 / 3|4 / 2 / 6|4 / 4|8.633 / 3.950|
|Machine learning|31 / 13|29|0 / 1 / 1|0 / 1 / 1|2 / 0|4.398 / 0.128|
|C++ beginner|89 / 41|88|0 / 0 / 1|0 / 0 / 1|1 / 0|4.255 / 0.344|

The 250 early exclusions were 201 skill mismatches, 37 possible reposts,
9 missing beginner labels and 3 assignments. C++ alone had 86 skill
mismatches. Repository language is weak evidence of an issue's actual
task. Keyword filters might also miss suitable work. No labeled sample of
all 201 exclusions was available to quantify that loss.

|Review reason, including provisional holds|Pass 1|Pass 2|
|---|---:|---:|
|Claimed|6|8|
|Unclear or conflicting|3|4|
|Funding uncertain|1|2|
|Unpaid signal|1|1|
|Withdrawn|1|4|
|Incomplete as primary reason|3|4|
|Competing PR|2|4|
|Unconfirmed closeout|1|1|
|Insufficient evidence|1|1|
|Proposal or claim|0|1|
|Conflicting evidence|0|1|
|Conditional reward|0|1|
|Total reviews|19|32|

These reasons are separate from completeness. On pass 2, nine reviews
were incomplete, including some with a more specific primary reason.
The funnel checks passed on every response. Of 77 candidates surviving
early filters, 23 were fully reviewed by the second pass (29.9%).

## Persistence, duplicate prevention and budget

- Pass 2 consumed 12 more timeline reads. Nine finished and three remained
  incomplete. Python also reused a previously reviewed React occurrence,
  [MisakaNet #7099](https://github.com/Ikalus1988/MisakaNet/issues/7099).
  Consequently complete occurrences grew by ten. Pending fell by thirteen.
  The cache hit rate was 40% on pass 2. The denominator includes checks
  for pending entries, excludes scheduling cursor lookups, and measures
  lookups rather than network requests saved.
- The third pass began at 13:25:44 UTC. Python alone used 0/4 GETs and
  2.741 seconds, with 12/49 cache hits. Python reached 33 pending, zero
  incomplete and 13 verified holds. The four new holds had unclear or
  conflicting amounts. The evaluation budget then stopped the pass with
  19 core requests left. Carrying the other profiles forward yields 250
  filtered, 41 pending, 9 incomplete, 27 verified holds and 0 ranked.
  This is a mixed snapshot, not a third complete six-profile pass.
- Across the 13 V3 requests, 18 search and 35 core GETs produced 35 distinct
  timeline URL/page pairs, with zero repeated pairs. There were 26 distinct
  completed timeline reads, 9 incomplete reads and 50/239 cache hits
  (20.9%). Median was 4.255 s and P95 was 8.633 s. No quota denial was
  reported in the main sample. A separate Python Telegraph request used
  3/4 GETs. The anonymous quota preflight was one additional request.
- In the fresh loopback control, React progressed from 8/0/4 to 4/2/6,
  0/4/8 and 0/3/9. Each triple is pending/incomplete/verified held.
  The four scans used 4, 4, 4 and 3 timeline GETs. Page two completed
  [Next.js #42846](https://github.com/vercel/next.js/issues/42846).
  [React #17355](https://github.com/react/react/issues/17355) and
  [Next.js #53473](https://github.com/vercel/next.js/issues/53473)
  still advertised another page. The React V3 and Miner calls together
  used 6 search and 19 core GETs. The focused pass cap was reached.
- **Recovery limitation, medium operational impact.** A terminal page
  with a mismatched comment count cannot resume. Reproduce by comparing
  PlantGuide #9 issue metadata with the first timeline page below, then
  repeating the FastAPI profile within TTL. In this sample all four FastAPI
  reviews stayed incomplete with no additional GETs on pass 2. Only #9's
  underlying count mismatch was independently confirmed. The scanner
  caches an incomplete row without a next-page checkpoint until expiry.
  This is a conservative hold. It does not justify accepting missing events.
  Monitor mismatch rates and distinguish these from resumable pages.
- No naturally occurring stale-revision reversal was observed. The bounded
  passes stayed inside TTL. Stale conflict quarantine, expiry and newer
  revisions were exercised by the offline regressions, not proven live.

## Independent original evidence

The later spot checks used anonymous GETs of each original
`https://api.github.com/repos/{owner}/{repo}/issues/{number}` and its
`/timeline?per_page=100&page=1` endpoint. Compare state, assignees,
author association, issue and comment reward markers, commands and linked
PR states. The checks used allowlisted markers rather than printing entire
discussions. All nine issues were open with zero assignees at the listed
UTC times on 2026-12-27. None of these timeline responses gave a next
page. An absent claim or PR means none identified in the inspected data.
A cross-reference alone does not establish a competing implementation.
Later observations cannot prove the exact earlier state.

|Issue and UTC time|Amount and authority|Claims and open linked PRs|Decision and explanation|
|---|---|---|---|
|[weilixiong/zeroeye #1](https://github.com/weilixiong/zeroeye/issues/1) 17:15:55|Owner advertised $30, currency unspecified. A visitor mentioned USDC.|[Claim](https://github.com/weilixiong/zeroeye/issues/1#issuecomment-4748155196) and two further claim commands. 18 open PR references including [#2](https://github.com/weilixiong/zeroeye/pull/2) and [#50](https://github.com/weilixiong/zeroeye/pull/50).|Claimed. Also below the Python minimum. No assignment inferred.|
|[alwaystrueio/devx-bounties #22](https://github.com/alwaystrueio/devx-bounties/issues/22) 17:15:56|Collaborator indicated pending funding. No fixed USD amount established.|Locked, zero comments, no claim or PR identified.|Conditional reward. No confirmed funded offer.|
|[mergeos-bounties/PlantGuide #9](https://github.com/mergeos-bounties/PlantGuide/issues/9) 17:15:57|Contributor mentions credit and token language. No confirmed cash amount.|[Attempt](https://github.com/mergeos-bounties/PlantGuide/issues/9#issuecomment-6863184345) and open PRs [349](https://github.com/mergeos-bounties/PlantGuide/pull/349), [350](https://github.com/mergeos-bounties/PlantGuide/pull/350), [351](https://github.com/mergeos-bounties/PlantGuide/pull/351).|Incomplete. Three comment events against six reported. Also poor evidence for low competition.|
|[lastmile-ai/mcp-agent #880](https://github.com/lastmile-ai/mcp-agent/issues/880) 17:15:59|No repository association. Proposal mentions $75, $150, $200, budget and USDC.|Zero comments, no claim or linked PR identified.|Funding uncertain. A plausible dollar hit without one authoritative USD offer.|
|[Ikalus1988/MisakaNet #7100](https://github.com/Ikalus1988/MisakaNet/issues/7100) 17:16:02|Owner states $0 and credit language.|[Bot claim text](https://github.com/Ikalus1988/MisakaNet/issues/7100#issuecomment-8116446063), no confirmed human claim or linked PR.|Unpaid signal. Also cited as excluded by the Miner.|
|[bad-antics/lateralus-lang #592](https://github.com/bad-antics/lateralus-lang/issues/592) 17:16:03|Unaffiliated issue author mentions $25, currency unspecified. No role-backed offer in timeline.|Claiming language in issue, zero comments. [PR #593](https://github.com/bad-antics/lateralus-lang/pull/593) open.|Competing PR. A board mention does not prove current availability.|
|[remotion-dev/remotion #14926](https://github.com/remotion-dev/remotion/issues/14926) 17:21:43|Unaffiliated $100 proposal and USDC terms. [Discussion](https://github.com/remotion-dev/remotion/issues/14926#issuecomment-8113898063) includes budget language.|Assignment discussion, no confirmed claim or linked PR.|Funding uncertain. Also exactly $100, below the strict above-$100 query.|
|[firecrawl/firecrawl #6684](https://github.com/firecrawl/firecrawl/issues/6684) 17:21:44|Unaffiliated $100 USD proposal. [Comment](https://github.com/firecrawl/firecrawl/issues/6684#issuecomment-8114393697) mentions USDT. No repository-role confirmation seen.|No confirmed active claim. [PR #6725](https://github.com/firecrawl/firecrawl/pull/6725) open.|Competing PR in Python pass 2. Dollar amount alone is insufficient.|
|[BitgesellOfficial/bitgesell #147](https://github.com/BitgesellOfficial/bitgesell/issues/147) 17:21:46|Contributor bounty mention, no fixed amount found. [Visitor comment](https://github.com/BitgesellOfficial/bitgesell/issues/147#issuecomment-5106812954) mentions USDT.|No claim command or competing PR identified.|Unclear reward. Potential beginner lead, no authoritative USD evidence.|

These checks used 18 successful core GETs and one timed-out attempt before
a successful retry. No ranked opportunity existed to sample. No checked
record established a missed qualifying offer. The sample was deliberately
diverse and small, so the false-negative rate remains unknown.

## Additional discovery controls

Eight separate exploratory search GETs examined open, public, unassigned
issues. Search terms included Python and TypeScript title and label searches
with 0–3 or 0–2 comments, USD bounty titles with 0–1 comments, Expensify/App
Help Wanted, firecrawl/firecrawl and remotion-dev/remotion. Dollar markers
included aggregators, credits and crypto. The unassigned Expensify label
search returned zero. Search-only probes were not counted as verified.

The focused script then ran the unchanged gates on two repository streams
using `is:issue is:open is:public no:assignee repo:OWNER/REPO bounty`.
Firecrawl with TypeScript excluded 30/30 on skill evidence, with more pages.
Remotion with Python found two, filtering one by skill and holding #14926
for uncertain funding. Total additional GETs for these two controls were
2 search and 1 core. Neither ranked. They are excluded from the main totals.

## API and offline evidence

All five routes returned HTTP 200 in both ASGI and real loopback runs.

|Route|Observed behavior|
|---|---|
|`GET /health`|Status ok, inherited API version 0.5.0. Use readiness for the Miner version.|
|`GET /ready`|Ready, Miner v0.9.0.|
|`GET /v1/demo`|Explicit synthetic mode. Ranked priorities 95, 85.|
|`POST /v3/opportunities`|Structured holds, coverage and empty ranked list. Counts reconciled and holds had reasons with no numeric score.|
|`POST /miner/v1/search`|Exactly answer, sources and brief. Python and React briefs were 61 characters each, with zero advertised leads. Python included [#7100](https://github.com/Ikalus1988/MisakaNet/issues/7100) and [#3130](https://github.com/bad-antics/lateralus-lang/issues/3130). React included [#7099](https://github.com/Ikalus1988/MisakaNet/issues/7099) and [agentic-human #2](https://github.com/Planeshiffhter/agentic-human/issues/2). These were exclusion references.|

**Synthetic positive control.** A temporary database, HTTPX mock transport
and owner-authored Python parser fixture with a $150 reward produced 200
on both POST routes. Both cited the same issue with one shared timeline
read. V3 scored 84 (40 skills, 25 evidence, 15 competition, 4 complexity,
0 freshness). Telegraph included the amount, priority and unverified
disclaimer. Endpoints use different search grammars and scoring displays.
No live positive explanation could be validated.

```powershell
python -m pytest backend/tests -q
python -m scripts.phase8_benchmark
python -m scripts.phase9_benchmark
python -m scripts.phase10_benchmark
git diff --check
```

The offline run used the project venv with a temporary database path and
GitHub credentials removed. All 433 tests passed in 27.18 seconds. Phase 8
passed 38 cases, Phase 9 passed 36, Phase 10 passed 10 original cases and
3 transition cases, detecting 11 mutations.

## Readiness

**GO for a supervised local demo** of transparent exclusions, evidence
links and incremental recovery. Label the positive fixture synthetic.
**NO-GO for production or Miner registration.** Before public deployment,
independently label a bounded set of genuine current offers and skill-filter
near misses. Measure live positive precision, missed opportunities and
timeline mismatch recovery under the same quota. Keep the evidence gates.
No wallet, paid service, remote write, deployment or registration was used.
