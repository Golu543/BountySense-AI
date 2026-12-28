# Phase 10 | Bounty availability (v0.9.0)

Run the Miner host locally with `python -m uvicorn backend.app.api.miner:app`.
Use one worker and a dedicated SQLite path as described in [Phase 9.1](telegraph-phase91.md).
The v1/v2 routes and Telegraph's `answer`, `sources`, `brief` contract are unchanged.

## Request

```http
POST /v3/opportunities
Content-Type: application/json

{"skills":["python","fastapi","react","pytest"],"minimum_reward":50,"maximum_reward":1000,"currency":"USD","difficulty":"beginner","competition":"low","limit":10}
```

Use distinct skills from Python, FastAPI, Django, Flask, React, JavaScript,
TypeScript, Node.js, MongoDB, SQL, C++, pytest, AI and machine learning.
Case is ignored. USD bounds are inclusive from 0.01 to 100000, with at most
two decimals. Difficulty and competition default to `any`. Optional filters
are `beginner` (explicit label) and `low` (also exclude observed interest).
The default limit is 10, maximum 30. Invalid profiles return 422. The shared
scan gate, storage, upstream and timeout errors use 429, 503, 502 and 504.

## Decisions and evidence

* Three [issue searches](https://docs.github.com/en/search-github/searching-on-github/searching-issues-and-pull-requests)
  prioritize the first skills. Labels, title terms and either another skill,
  a beginner query, a repository board reference or the
  [Expensify Help Wanted feed](https://github.com/Expensify/App/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22Help%20Wanted%22)
  seed the sample. An anonymous feed check returned three priced titles, all
  assigned. The [Lateralus board](https://github.com/bad-antics/lateralus-lang/blob/main/BOUNTIES.md)
  was accessible through GitHub Contents. The existing narrow board parser
  only corroborates discovered issues. Board references stay separate.
  No marketplace API, payout service or arbitrary user URL is called.
* GitHub issue IDs deduplicate hits. Literal title, body or label skill
  evidence is required. Explicit conflicting task languages, assignments,
  mirrors and missing beginner labels can stop verification early.
  Repository language alone is weak evidence. All skills contribute to
  scoring even though only up to three seed searches.
* [Timeline events](https://docs.github.com/en/rest/issues/timeline) are
  processed in upstream order. A contributor can release their own claim.
  Repository-role confirmations need a matching comment URL. A scoped
  release clears the named claim, and an explicit general release from a
  repository role can clear remaining claims. A reopen preserves adverse
  evidence. Untrusted reports may hold a lead. Bot messages cannot confirm
  payment or release a human claim. Duplicate PR URLs count once, bot PRs
  trigger review, actor hashes deduplicate people without returning logins.
  The last 30 days define recent implementation activity. Interest is separate.
* The result has `opportunities`, `held`, `board_references` and `coverage`.
  Held rows have no numeric priority. Counts include early filter failures
  without returning every rejected issue. `advertised_amounts` can include
  mentions and noncash figures. Only the existing complete audit and
  repository-role citation gates can establish a USD `reward` string.
  `available_for_review` means ask the maintainer. No personal eligibility,
  escrow or payment is verified. A qualifying reward can still be outside
  the profile. Public history is limited to this issue and its timeline.
* Score out of 100 combines matched skill fraction (30), repository role
  (16–20), passed availability gate (15), competition (15 less interest
  and contributor penalties), complexity label (0–10) and cited offer age
  (0–10). Ties use canonical URLs. These weights are heuristics.
* The default scan reads up to three 30-item search pages across streams,
  four timeline pages of 100 events, one optional board and a shared
  transient retry. Repeat the same profile within TTL to resume. A new
  issue cache namespace requires one fresh read after upgrade. Existing
  revision records accept the enriched fingerprint only when its legacy
  projection agrees. The timestamp is the first page read, never advanced
  by a cache hit. Conflicting, partial or stale evidence cannot rank.
  Review `coverage.complete`, failures and pending counts before relying
  on a zero. A complete timeline still only covers visible public events.

## Reproduce

```powershell
python -m pytest backend/tests -q
python -m scripts.phase8_benchmark
python -m scripts.phase9_benchmark
python -m scripts.phase10_benchmark
git diff --check
```

Offline baseline 279 tests. With v3, 308 passed. Synthetic benchmarks
passed 38/38, 36/36 and 10/10 respectively. Phase 10 replays fixed HTTP
fixtures through discovery, quota, deduplication and ranking, expecting
one exact cited USD result and nine holds. These fixtures cannot estimate
live precision or recall.

## Anonymous public evaluation on 2026-12-27 UTC

Run `python -m scripts.phase10_live` explicitly for a new sample. Each run
uses a temporary SQLite database. Results change. Elapsed seconds exclude
waiting between profiles. Calls are search/core GETs. Verified counts mean
complete timelines. Claimed includes self-reports and may overlap incomplete.
Rejected includes preliminary filters and reviewed holds. Incomplete counts
include pending work and partial reviews, so do not add them to rejected.

Initial development sample, four timeline reads per profile. The TypeScript
row uses a fresh retry after quota reset. The first truncated request saw
30 issues, 24 repos, one complete check, zero ranked or claimed, 29 skill
mismatches and one insufficient, zero incomplete, 1/1 calls in 3.19 s.

|Profile|Issues|Repos|Verified|Ranked|Claimed|Rejected|Incomplete|Calls|s|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|Python > $100|77|12|4|0|1|35|42|3/4|6.39|
|React beginner|58|40|4|0|1|49|9|3/4|6.94|
|FastAPI low|30|13|0|0|1|30|4|3/4|5.60|
|TypeScript $50–500|44|37|3|0|1|36|9|3/4|5.92|
|Machine learning|31|13|1|0|1|31|1|3/2|4.98|
|C++ beginner|89|41|1|0|0|89|0|3/1|3.89|

|Profile|Rejection counts|
|---|---|
|Python|23 possible repost, 8 skill, 1 claim, 1 unclear, 1 conflict, 1 unpaid|
|React|32 skill, 7 missing beginner label, 3 assigned, 3 possible repost, 1 withdrawal signal, 1 claim, 2 unclear|
|FastAPI|17 skill, 9 possible repost, 3 incomplete, 1 claim|
|TypeScript|29 skill, 3 possible repost, 1 competing PR, 1 claim, 1 conflict, 1 insufficient|
|Machine learning|28 skill, 1 possible repost, 1 competing PR, 1 claim|
|C++|86 skill, 2 missing beginner label, 1 unclear|

Final classifier recheck with `phase10_live.run(path, checks=1)` in another
temporary directory after tightening citation, expiry and release rules.
All profiles again had more search pages. There were no qualifying results.

|Profile|Issues|Repos|Verified|Ranked|Claimed|Rejected|Incomplete|Calls|s|Reasons|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
|Python|77|12|1|0|1|32|45|3/1|5.89|23 possible repost, 8 skill, 1 claim|
|React|58|40|1|0|0|49|12|3/1|4.62|32 skill, 7 label, 3 assigned, 3 possible repost, 1 withdrawal signal|
|FastAPI|30|13|0|0|0|27|4|3/1|3.46|17 skill, 9 possible repost, 1 incomplete|
|TypeScript|44|37|1|0|0|33|11|3/1|3.39|29 skill, 3 possible repost, 1 competing PR|
|Machine learning|31|13|1|0|0|30|1|3/1|3.23|28 skill, 1 possible repost, 1 competing PR|
|C++|89|41|1|0|0|89|0|3/1|4.59|86 skill, 2 label, 1 unclear|

### Independent public spot checks

Separate direct reads of eight issue records and two comment lists used
only allowlisted evidence markers, amounts, association and assignment
metadata. These ten core requests and two source probes are separate from
the tables. No positive candidate existed to cross-check.

* [zeroeye #1](https://github.com/weilixiong/zeroeye/issues/1) showed a
  $30 owner advertisement, below the requested threshold, and contributor
  claim language. [Bounty-Hunters #860](https://github.com/UnsafeLabs/Bounty-Hunters/issues/860)
  showed a contributor-authored $115 mention and competing claim language.
  Neither establishes a confirmed assignment.
* [mcp-agent #880](https://github.com/lastmile-ai/mcp-agent/issues/880)
  included proposal language, $75, $150, $200 and USDC. [MisakaNet #7100](https://github.com/Ikalus1988/MisakaNet/issues/7100)
  contained $0 and credit language. Neither supports a single positive USD offer.
* [PlantGuide #9](https://github.com/mergeos-bounties/PlantGuide/issues/9)
  had six comments and credit language. [Bitgesell #147](https://github.com/BitgesellOfficial/bitgesell/issues/147)
  had a contributor bounty mention without a dollar amount in the issue.
  [Lateralus #592](https://github.com/bad-antics/lateralus-lang/issues/592)
  included a $25 mention by an author with no repository association.
  [Lux #69](https://github.com/Spectral-Finance/lux/issues/69) had a
  collaborator's $2,500 mention and 12 comments. This spot check alone
  cannot establish active claims or validate every timeline decision.

### Remaining limits

Skill filtering dominated the sample. Search language can describe the
repository while the task says little about the implementation. Text rules
can mistake instructions, quotes, hypothetical or historical statements for
activity, miss paraphrases, or over-hold a reopened issue. ISO calendar
deadlines use UTC days. Claim expiry needs an explicit release signal.
Bot confirmations are advisory. Public actor identity can change or be
missing. A cross-reference may be unrelated to the task. Revisit more pages
within budget and independently label real positives before drawing
conclusions about ranking quality. No live payment or eligibility validation
was performed.
