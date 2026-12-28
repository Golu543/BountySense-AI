# Phase 10.1 | Availability and discovery recovery

This phase tightened the Phase 10 availability checks and tested discovery recovery with synthetic upstream data.

## Decision path

Both the Telegraph provider and `POST /v3/opportunities` use the same
GitHub timeline, offer audit and availability decision. GitHub issue IDs
and revisions identify cached evidence. A complete timeline requires an
exact unique comment count and usable linked PR evidence. Ranking also
requires a cited repository-role human offer, consistent amount, USD
evidence and no blocking activity or eligibility condition.

Telegraph still returns `answer`, `sources` and `brief`. The legacy scanner
retains competition observations for its callers. The renderer separates
them from ranked leads. A competing PR can retain an explicitly excluded
advertised amount and source. Claimed tasks receive a hold notice.
V3 returns structured holds and per-profile filtering. Their query
grammars, sampling and displayed result counts can differ.

## Audit resolutions

|ID|Reproduced problem and correction|
|---|---|
|H-01|Foreign dollar codes and gift cards ranked as USD. Normalize USD forms and reject conflicting units, crypto, credits, gift cards and ambiguous codes. Preserve issue or comment citations.|
|H-02|Past awards, transfers and funding promises ranked. Detect settlement, conditional funding, negation and historical references. Distinguish payment on merge and discard quoted or fenced examples.|
|H-03|One release cleared concurrent claims. Resolve within a clause by actor or named target. A singular unnamed expiry requires one claimant. Questions, contradictory statements and bot releases cannot clear claims. Preserve separate proposals and renewed claims.|
|H-04|An old timeline returned after a withdrawal and cache expiry. Persist a conflict sentinel in the existing revision ledger and in memory. Only a strictly newer revision resets quarantine, then all normal authority and evidence checks apply again. No schema reset.|
|H-05|Assignment labels and geographic restrictions slipped through. Combine textual restrictions, labels, current assignment metadata and assignment events. Personal eligibility remains unknown without evidence.|
|H-06|Malformed PR evidence and extra comments looked complete. Preserve unknown activity as an incomplete marker and require matching unique comment counts before promotion.|
|M-01|A Python language declaration rejected a FastAPI task. Check explicit skill hits against compatible Python, JavaScript, TypeScript and C++ ecosystems. A language alone cannot establish a framework hit. Added CMake, GoogleTest and Catch2.|
|M-02|Disclaimers and keyword lists earned points. Filter negated, quoted and irrelevant clauses, cap dense lists and count unique skill hits.|
|M-03|A visitor or bot proposal displaced an owner amount. Use authoritative reward entries for amount conflict decisions, while retaining mentions and conservative adverse evidence checks.|
|M-04|Historical assignments and withdrawals remained sticky. Track assignments in event order, scope unassignment and recognize explicit cited reinstatement after a standalone withdrawal. Reopening alone cannot erase a payment or claim.|
|M-05|A claim on page one stopped pagination. Retain checkpoints for reversible claim activity and resume within the same request budget across process restarts.|
|M-06|An early page could expire during a scan. Recheck the oldest evidence before returning. Expiry conservatively suppresses the sample's ranked results and marks partial coverage.|
|M-07|Expired sessions looked like expired rewards. Scope expiry to offer language, ignore quoted interest and detect submitted proposals.|
|M-08|The old benchmark accepted invalid scores, restrictions, incomplete evidence and missing reasons. Check exact decisions, citations, counts, timestamps, breakdowns and ordering against independent expectations.|
|L-01|Remove the constant availability bonus. Hard gates run before scoring. Maximum components are skills 40, source role 25, competition 15, complexity 10 and freshness 10.|
|L-02|Overlapping summary counts obscured attrition. The new mutually exclusive funnel reconciles to discovered occurrences.|
|L-03|Remove only the trailing blank line from the original Phase 10 tests. Preserve every assertion.|

## Recovery and measurement

The existing repository interleaving and evidence-first queue remain.
A bounded per-profile, per-page turn records where to resume after the
last allowed timeline request. Slow candidates and repeated failures no
longer monopolize the first slot. Completed entries are reused while fresh.
The default four timeline requests, search streams, retry allowance, quota
accounting, SQLite lease and response size caps remain unchanged. New cache
namespaces avoid reuse of older decisions. Upgrade can require fresh reads.

In `coverage.funnel`, add `filtered`, `pending`, `incomplete`,
`verified_held` and `ranked` to obtain `coverage.discovered`.
Verified holds plus ranked equal verified. Ranked is counted before the
response limit. Existing aggregate incomplete includes pending work.
Reasons and classifications remain diagnostic dimensions.

The earlier development sample in [Phase 10](telegraph-phase10.md) had
329 query occurrences. The documented figures imply 251 early filters
(200 skill, 39 possible repost, 9 beginner and 3 assignment), 59 pending,
6 incomplete reviews, 13 verified holds and zero ranked. These are
historical aggregates. Raw responses were unavailable to replay, so any
improvement in real-world recall remains unmeasured.

## Reproduction and results

Use the project virtual environment and an isolated temporary database.
Leave live options disabled. The regression suite uses mock transports
and temporary SQLite files for restart, conflict and scheduling probes.

```powershell
python -m pytest backend/tests -q
python -m scripts.phase8_benchmark
python -m scripts.phase9_benchmark
python -m scripts.phase10_benchmark
git diff --check
```

The first 65 independent regressions produced 50 failures and 15 passing
controls before product edits. Additional adversarial batches tested
ambiguous units, historical terms, actor scope, code examples, repeated
skills and recovery. One new comparison originally varied the comment
count and therefore freshness. Both sides now use one comment.

Final offline results were 433 passing tests, including the original 308
and 125 new cases. Phase 8 passed 38 cases, Phase 9 passed 36 and Phase 10
passed its original 10 plus 3 transition and ordering cases. The benchmark
rejected all 11 injected mutations on copies of synthetic responses.

|Mutation group|Detected|
|---|---|
|Score 999, restricted eligibility, incomplete evidence, missing reason|4/4|
|Wrong amount, wrong currency, fabricated citation|3/3|
|Stale timestamp, restored withdrawn lead, incorrect release, reversed order|4/4|

## Remaining limits

Rules interpret English phrasing and public GitHub activity. They cannot
prove payment, personal eligibility, or the absence of off-platform
claims. Bare dollars retain the project's USD convention unless conflicting
units are detected. Unknown wording, multilingual terms, mixed-language
tasks and ambiguous status history may require manual review. Persistent
conflicts deliberately reduce recall until the issue revision changes.
Scheduling depends on TTL, cache capacity and GitHub quota. A continuous
stream of changes may prevent a complete scan.

The corrected snapshot is suitable for local review and a subsequent
bounded public evaluation. Production release should wait for independently
checked real positives, negative samples and recovery measurements.
No live evaluation, deployment or registration occurred in this phase.
