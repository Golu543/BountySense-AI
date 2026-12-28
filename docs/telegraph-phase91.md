# Phase 9.1 | Reliability and correctness hardening

This change keeps the v0.8.0 HTTP search contract. The new tests are in
[backend/tests/test_phase91.py](../backend/tests/test_phase91.py).
The first 37 new cases produced 36 failures before fixes. The existing
benchmark already caught a replaced currency symbol. It missed a conflicting
currency suffix and five other evidence mutations. Further adversarial runs
covered migration, evidence expiry, board details and incomplete scans.

## Operating safely

Fresh installs initialize a dedicated SQLite database. Use one local worker.
The previous Phase 9 database lacks an application ID. By default an
unrecognized file results in a storage error, including for legacy API scans
that share quotas. It is never automatically reset. Only if the configured
file is your own backed-up Phase 9 v2 database, stop other workers and opt in
to adoption for one launch. Keep the same path so quota state is retained.

```powershell
$env:BOUNTYSENSE_ADOPT_V2 = '1'
.\venv\Scripts\python.exe -m uvicorn backend.app.api.miner:app --host 127.0.0.1 --port 8002 --workers 1 --no-access-log
```

Request GET /ready on localhost to initialize storage. After stopping the
server, remove the opt-in from that shell before normal launches.

```powershell
Remove-Item Env:BOUNTYSENSE_ADOPT_V2 -ErrorAction SilentlyContinue
```

Adoption requires the exact original four table definitions and v2 marker.
It adds the revision ledger and SQLite application ID without deleting the
old tables. Older cache and cursor formats are deliberately not reused.
Historical quota records remain. Unmarked v1, unrelated files and unexpected
DDL are refused. The application ID is an identity check, not authentication.
Keep this unencrypted database private. No real database was migrated during
development.

GET /diagnostics returns 404 by default and is omitted from OpenAPI. Set
BOUNTYSENSE_DIAGNOSTICS=1 only on a private loopback server for temporary
inspection. A direct loopback peer is required. Do not expose through a reverse
proxy that makes all clients appear local. Never include credentials in queries.

## Audit findings and regression coverage

| ID | Root cause | Change and evidence |
| --- | --- | --- |
| H-01 | Line-local price matches missed payment history, non-cash units and contingent offers. | Context and unit checks hold or reject these. Positive cash statements and negation cases are tested. |
| H-02 | Page invalidation forgot the newest known revision after a refresh or expiry. | Persist timestamp and fingerprint per issue. Reject older observations and quarantine equal-time conflicts until a newer revision. Completed or terminal timeline digests also reject contradictory replays. |
| H-03 | A two-page accumulator lost the continuation. | Save next page and deduplicated review events. Tests cover four pages, duplicate comments, restart, large discussions and incomplete counts. Decisive negative evidence may end review early without producing a lead. |
| M-01 | Late quota headers overwrote reservations. | Same-window remaining counts only decrease. Older or expired reset windows cannot replace newer primary balances. Secondary cooldowns remain separate. |
| M-02 | Questions and quoted text were parsed as status changes. | Exclude inquiries from comment evidence while retaining comment identity. Non-authoritative closeout assertions are held separately. |
| M-03 | Presence of a URL and task name was enough for benchmark success. | Validate exact offer line, role, USD value, ordered URLs, eligibility disclaimer and rejection summaries. Mock language qualifiers are exact. |
| M-04 | Table names alone authorized migration. | Check application ID, schema version and complete stored DDL. Temporary foreign databases must remain byte-identical. |
| M-05 | Scans parsed every cache record inside a write transaction. | Read by primary key and decode after transaction exit. Inspection-only load is separate. |
| M-06 | Clients loaded unbounded responses. | Async and legacy requests require identity encoding, check length and enforce 4,000,000 bytes while streaming. |
| M-07 | Later source errors discarded prior work. | Retain completed rows and record partial status with a safe reason. A 32-second network budget leaves time for rendering within the 35-second API deadline. Initial failures still return errors. |
| M-08 | Board joins used titles without checking review outcomes. | Require completed review, task/language consistency, no assignment, claim or linked open PR signals and compatible amounts. Inspect board section details too. Board rows remain excluded from leads. |
| L-01 | Diagnostics were broadly readable. | Off by default, opt-in plus peer check. |
| L-02 | Expired workers could continue writing. | Owner checks and renewal occur in the same transaction as each scan operation. Expired or displaced workers lose write access. |
| L-03 | Every issue update earned freshness points. | Prefer the cited repository statement and creation dates. Missing creation dates fall back to update time only for comment-free records. Untrusted bumps cannot refresh older offers. |
| L-04 | Only .env was ignored. | Ignore .env.* at all levels, allow .env.example. |
| L-05 | Live benchmark printed prompts, excerpts and sources. | Emit only numeric case IDs, status and match indicators. Regression uses a mock provider even in the logging test. |

## Reproduce offline

```powershell
.\venv\Scripts\python.exe -m pytest backend/tests -q
.\venv\Scripts\python.exe -m scripts.phase8_benchmark
.\venv\Scripts\python.exe -m scripts.phase9_benchmark
.\venv\Scripts\python.exe -m pytest backend/tests/test_phase91.py -q -k m03
git diff --check
```

Recorded run: 198 original plus 81 new tests passed. Phase 8 matched 38/38
(median 1.53 ms, p95 5.93 ms). Phase 9 matched 36/36 (median 1.41 ms, p95
86.60 ms), with 18 positive answers, nine honest empty reviews, two missing
records and seven unsupported requests. A separate controlled mutation run
flagged all seven corrupted GitHub offers for each of wrong amount, currency
and substituted citation. It flagged 16 changed eligibility disclaimers,
four changed assignment summaries and five changed member roles. The committed
benchmark format is intentionally strict about the rendered English wording.
These are synthetic checks, not a new live search or independent qualification.

## Boundaries

Search progress is per normalized filter and shared by equivalent local
requests. A fresh issue revision starts a new review. A conflicting snapshot
can suppress a valid lead pending a newer observation. The ledger stops at
100,000 distinct issues rather than silently dropping stale-evidence protection.
TTL, the 160-record cache, 4 MB serialized record and 32 MB aggregate bounds
still apply. Very large evidence sets can need a fresh scan. Budget exhaustion
or a missing page never establishes payment. GitHub can change a timeline
between reads. Classification is conservative English text matching, not a
guarantee of currency, eligibility or availability. No live validation,
registration, wallet operation or deployment was performed.
