# Phase 11.1 · Discovery quality and evidence

See [Phase 11 startup instructions](frontend-phase11.md) for local setup. Restart the backend after updating Python code and use a disposable database.

## Search trace

The React search box trims the phrase, validates it, and sends JSON through Vite. The browser test checks that the complete wording reaches `POST /api/miner/v1/search`. The proxy strips `/api` and FastAPI receives this body at `POST /miner/v1/search`.

```json
{"query":"Find Python open source bounties with rewards above $50"}
```

The public router recognizes a bounty target and validates the closed grammar before invoking the provider. The original parser consumed the bound and filler words, leaving an unknown token, “rewards”. FastAPI returned 422 with code `unsupported_query`. The original short Python query returned 200. After adding constrained reward wording, task targets and the two-skill introduction, both requests returned 200 in local ASGI tests with synthetic upstream data. Above $50 starts at $50.01. Unknown terms, competing bounds, disjunctions and unsupported currencies still fail. This deterministic grammar supports a subset of English. The three-field miner response is unchanged.

## Verification scheduling

The old queue distributed only the first slot per repository and resumed score order afterward. The new queue preserves score order within repositories and cycles through nonempty groups. Complete cached reviews cost no timeline slot. The saved turn and existing pagination checkpoints survive restarts.

The user reported 18 of 21 held rows from one repository (85.7%). Held rows may include assignments rejected before a timeline request. That export is a different population from scheduled requests. No full export was attached for replay.

A controlled fixture used 20 eligible issues split 10/5/5 across A, B and C. Both versions spent six timeline requests on pass one. Both reached three repositories and left 14 pending. The largest share fell from 4/6 to 2/6. The order changed from A B C A A A to A B C A B C. Reopening a temporary SQLite database between passes produced 6, 12, 18 and 20 completed checks, with 14, 8, 2 and 0 pending. Each issue was requested once. A concentrated candidate pool can still produce a concentrated result set.

## Public evidence snapshot

At 2026-12-27 18:37:31–33 UTC, anonymous GitHub REST reads returned two issue records, both timelines and the root board. Those responses were replayed in memory through the classifier with a synthetic two-item discovery envelope, Python and a USD 20–2,000 profile. No broad GitHub search was run. Both were open and unassigned, both reviews completed and neither ranked. Across inspection and replay there were nine direct anonymous REST reads, in addition to browser-independent public page inspection. Source links can change over time.

- [Issue 3050](https://github.com/bad-antics/lateralus-lang/issues/3050) matches the [benchmark-ingest board entry](https://github.com/bad-antics/lateralus-lang/blob/main/BOUNTIES.md#L17) advertising $250. The opening author reported both a claim and completed work. No maintainer confirmation or payout was established. The author mentioned Ko-fi. The [board policy](https://github.com/bad-antics/lateralus-lang/blob/main/BOUNTIES.md) mentions GitHub Sponsors, Ko-fi and Bitcoin/Lightning, a merge condition and a quarterly contributor limit. A dollar symbol alone does not settle an agreed currency or payout method. The previous activity loop missed the opening statement. The replay found one self-reported claim, zero confirmed claims, one implementation report and four open linked PRs ([3062](https://github.com/bad-antics/lateralus-lang/pull/3062), [3064](https://github.com/bad-antics/lateralus-lang/pull/3064), [3066](https://github.com/bad-antics/lateralus-lang/pull/3066), [3067](https://github.com/bad-antics/lateralus-lang/pull/3067)). [3059](https://github.com/bad-antics/lateralus-lang/pull/3059) was closed. Links signal possible competition. Their actual implementation overlap was not reviewed.
- [Issue 3113](https://github.com/bad-antics/lateralus-lang/issues/3113) proposes a Python/Lateralus comparison. The author asks about $25 and Bitcoin. No issue-specific funded offer was established. The replay found one proposal, zero active claims and zero open linked PRs. It was held as a proposal.

## Interpretation and controls

- A completed review measures timeline coverage. It cannot certify payment, current eligibility or an accepted solution. Original posts, trusted confirmations, proposals, implementation reports, assignment and PR references have separate indicators. Work by itself no longer creates a pending proposal with a zero count.
- Listings tied to held issues are context only. One optional board request remains the limit. Method names extracted from an issue and a board are separate mentions. Neither is a receipt. This parser recognizes a limited current-open Markdown format and exact bounty titles.
- A port with explicit direction records source, target and related skills. A Python source alone cannot establish a Python implementation requirement. Ambiguous prose and tasks with multiple implementations still need human review.
- USD bounds apply to ranked repository offers. Held cards explain out-of-range offers, unclear currencies, non-cash terms, missing evidence and unverified mentions. A $0 mention cannot qualify. A repository offer of $10 falls outside a $20 minimum. No conclusion about the particular original exported rows is possible without their evidence.
- In Live structured discovery, an incomplete, uninterrupted scan can offer **Auto-review**. It requires a click, issues at most three additional sequential searches and waits five seconds between successful passes. The default server budget allows four timeline requests per pass. Search streams and the optional board read use separate existing budgets. Stop cancels browser waiting. A server scan already admitted may finish. The loop stops on stalls, completion, page changes, failures, rate limiting or the pass cap. The last successful report remains visible. Repeated passes describe snapshots and must not be added together.

## Reproduction and checks

Run the following from the repository root with the Phase 11 loopback servers available for Chrome.

```powershell
$env:BOUNTYSENSE_DB = Join-Path ([IO.Path]::GetTempPath()) ("phase111-" + [guid]::NewGuid().ToString("N") + ".sqlite3")
.\venv\Scripts\python.exe -m pytest backend/tests -q
.\venv\Scripts\python.exe -m scripts.phase8_benchmark
.\venv\Scripts\python.exe -m scripts.phase9_benchmark
.\venv\Scripts\python.exe -m scripts.phase10_benchmark
Set-Location frontend
npm.cmd run build
npm.cmd run lint
npm.cmd run typecheck
npm.cmd run test
npm.cmd run smoke
```

All 458 backend and 30 frontend tests passed. Phase 8 had 38 correct routes and zero failures. Phase 9 had 36 cases with zero mismatches. Phase 10 passed 10 original and three transition cases and caught 11 mutations. Its exact competition comparison now checks both additional counters. All benchmarks are offline. Build, lint and type checking passed with two non-blocking Zod comment warnings during bundling.

Chrome passed the demo smoke test at 1440, 390 and 320 pixels. A separate intercepted structured response with 12 reviews of 21 scanned exercised the progress bar and automatic stall stop at all three widths. Each click issued one follow-up. No horizontal page overflow was observed. The held reason selector and mobile evidence drawer were also exercised. This is local validation. Production traffic and sustained quota behavior remain untested.
