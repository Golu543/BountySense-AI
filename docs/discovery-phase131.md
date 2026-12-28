# Phase 13.1 — Discovery quality

## Scope and reproducibility

Baseline `0b27956`, public checkout. All times below are UTC on 2026-12-28.
The Railway observations came from the user. No Railway configuration, logs,
credentials or production storage were accessed. Without the exact filters,
revisions and timelines, the historical cloud counts cannot identify individual
rejections. The two pages are separate samples.

Run from the project root with the development requirements installed. Use a
fresh local database path for tests. The default benchmark is synthetic. The
last command is opt-in and uses anonymous GitHub reads.

```powershell
$env:BOUNTYSENSE_DB = Join-Path $env:TEMP ("audit-" + [guid]::NewGuid() + ".sqlite3")
python -m pytest backend/tests -q
python -m scripts.phase8_benchmark
python -m scripts.phase9_benchmark
python -m scripts.phase10_benchmark
python -m scripts.phase131_benchmark
Push-Location frontend
npm.cmd ci --no-fund --no-audit
npm.cmd run test
npm.cmd run lint
npm.cmd run typecheck
npm.cmd run build
Pop-Location
python -m scripts.phase131_benchmark --live
```

For an offline baseline comparison, export `backend` and `scripts` from
`0b27956` with git archive to an empty temporary directory. Copy the new
benchmark module there and run it from that directory with the same interpreter.
The nonzero baseline exit is expected. The mock search returns predefined
records regardless of query, so this tests decisions, not retrieval recall.

## Findings

The initial structured search used a Python repository-language label query,
required React and bounty together in titles, and searched TypeScript and
bounty anywhere in title or body. The last stream sorted by creation time.
This matched promotional pricing, unrelated resource suggestions and
contributor requests. Repository language alone is not a task requirement.
The engine also accepted arbitrary labels, reproduction snippets and links as
skill evidence. A suffix like 125 USD was normalized in bodies but skipped in
titles, hiding offers and sometimes hiding a conflict with the body.

The revised three streams for this profile use the bounty label with Python
repository language, the bounty label with React in title or body, and bounty
in the title of TypeScript repositories. They sort by update time and exclude
three observed syndicators and the zero-bounty label. Ranking still requires
task evidence. Named task modules can identify a language. An extension does
not establish a framework. Quoted code, metadata, common reproduction text
and source-only port languages are discounted. High-confidence noise is
filtered before spending timeline requests. Possible maintainer follow-ups
and assignment context are retained. Trusted amount evidence remains subject
to currency, status, competition, complete timeline and citation gates.
Changes in retrieval and normalization use separate cache keys. Revision
and timeline integrity guards remain active.

## Measurements

| Source | Scanned | Repositories | Filtered | Complete checks | Pending | Incomplete reviews | Ranked |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Cloud page 1, user report | 59 | unknown | 34 | 25 | 0 | 0 inferred | 0 |
| Cloud page 2, user report | 55 | unknown | 32 | 16 | 7 | 0 inferred | 0 |
| Baseline 11:26:39 | 63 | 25 | 33 | 8 | 22 | 0 | 0 |
| Revised 11:32:18 | 90 | 50 | 63 | 5 | 19 | 3 | 0 |

Both local scans used Python, React and TypeScript, default USD bounds, any
difficulty and competition, page 1, three streams of up to 30 results, eight
timeline checks, in-memory state and no board expansion. Each used 3 search
requests and 8 core requests. Neither reported throttling. Both indicated
further pages. A timeline request may retrieve only part of one issue.
The revised run preceded final defensive checks for ambiguous prices,
incidental language and interrupted search. Live pages can change between calls.
The deployed application can use different budgets and persistent caching.

Baseline early exclusions were 22 reposts and 11 skill mismatches. Of eight
reviews, three were proposals or claims, three unclear, one conflicting and
one competing. Revised early counts were 36 skill mismatches, 16 proposals
or claims, four reposts, four assigned, two unpaid and one decoy. Eight
reviewed records showed four competing PR states, two claims and two prior
payments, including three incomplete timelines. These states may overlap
other disqualifiers. A held record can lack a verified USD amount.

At 11:37:49 a separate paired comparison fed the same 90 deduplicated public
records from the revised three searches into both versions of profile_queue.
No timelines were fetched. Baseline queued 33 and revised queued 27.
The assigned four are shown as held without timeline checks. This is a
queue-size comparison, not a precision or recall estimate.

On 14 fixed synthetic cases the baseline incorrectly ranked subscription
pricing, environment text, a URL, a reproduction note and conflicting amounts.
It missed the suffix-only title and explicit module path. The revision had
zero mismatches including amount, source, skill and payment assertions.
These fixtures do not establish real-world yield.

## Public evidence and access review

Observations are snapshots, not ongoing statements of eligibility. No issues
were claimed, no external account was used and no project code was executed.

| Original evidence | Observed status and decision |
| --- | --- |
| [Argreed #2](https://github.com/decentralpark1/bounty-argreed/issues/2) | Open, unassigned. Owner advertised US$5 for the best entry before 29 December 00:00 UTC, settled in ETH or USDC. The first 100 events included 89 open PR references including [#10](https://github.com/decentralpark1/bounty-argreed/pull/10). Both queues accepted it for checking. Currency and competition preclude a clean USD opportunity. |
| [Optfern #1](https://github.com/decentralpark1/bounty-optfern/issues/1) | Open, unassigned. Owner explicitly marks the policy unfunded. Previously queued, now excluded early. |
| [Crystal-PDF #3](https://github.com/iii123iii/Crystal-PDF/issues/3) | Open, unassigned. Owner advertises 100 USD for mobile responsiveness. No named profile skill. At least 33 open PR references in 100 events including [#4](https://github.com/iii123iii/Crystal-PDF/pull/4). A possible human lead, no basis to assert React or TypeScript. |
| [Zeroeye #1](https://github.com/weilixiong/zeroeye/issues/1) | Open, unassigned. Python task in a TypeScript repository. Owner signals $30 with LT denomination and [open competition](https://github.com/weilixiong/zeroeye/pull/2). Retrieved by the revised search, held back from cash inference. |
| [TentOfTrials #1](https://github.com/therapyneuroflex-source/TentOfTrials/issues/1) | Owner's $50 LT wording and competing PR. Baseline held it. |
| [Expensify #110658](https://github.com/Expensify/App/issues/110658) | Open $250 title with External and Help Wanted labels. One assignee. All five open Help Wanted hits had assignees. [Project rules](https://github.com/Expensify/App/blob/main/contributingGuides/CONTRIBUTING.md) require proposal acceptance before a PR. Assignment may be administrative. The engine cannot resolve this reliably and a title alone is insufficient. |
| [Lateralus board](https://github.com/bad-antics/lateralus-lang/blob/main/BOUNTIES.md) and [#3242](https://github.com/bad-antics/lateralus-lang/issues/3242) | Board lists benchmark-ingest at $250, first merged, one per person per quarter, issue before starting. The linked issue is a contributor claim. Existing board support is context only. |
| [Firecrawl #6749](https://github.com/firecrawl/firecrawl/issues/6749) | Open $100 proposal by a non-member, zero comments. No project offer. Previously queued, now excluded. Check [program terms](https://www.firecrawl.dev/bounty-cla) separately. |
| [Ananke #403](https://github.com/its-not-rocket-science/ananke/issues/403) and [Runbox #2073](https://github.com/runbox/runbox7/issues/2073) | Requests for consideration at $100 and US$25. TypeScript appeared in reproduction or tooling context. No validated offer in the baseline. |
| [SecArchive #4](https://github.com/MDKAIF302/SecArchive/issues/4) | Product subscription prices, unrelated to contributor compensation. Similar suggestions appeared in other repositories. |
| [Warpspeed #7](https://github.com/warpspeedopen-source/warpspeed-bounties/issues/7), [OpenAO #14](https://github.com/Bitcoindefi/OpenAO/issues/14), [Bitbox #12](https://github.com/bigearth/bitbox-cli/issues/12) | Revised run observed claim, competing PR and already-paid signals respectively. Advertised amounts were not confirmed cash offers. |

The [Algora documentation address](https://docs.algora.io/) redirected to a
hiring site during review. A current public bounty API and access terms were
not established. No scraper or third-party connector was added.

## Reading coverage

Page review completion concerns only the retrieved queue. The timeline bar
uses scanned minus prefiltered as its denominator. The analytics ring still
shows completed checks divided by all scanned issues. Pending and started
but incomplete are disjoint in the funnel. The legacy top-level incomplete
field includes both. Held groups include assignments filtered without a
timeline and should not be added to funnel totals. The configured page cap
can stop discovery while GitHub still reports more. The next page depends
on the same filters and a valid cursor within its TTL. An interrupted search
must not advance the cursor. Repeating a search can refresh the current page.

The sample remains biased by keyword choice, skill order, GitHub indexing and
repository activity. Project labels and explicit paths are imperfect. Some
legitimate unlabeled or implicit tasks will be missed. No positive unclaimed,
complete, skill-matched USD offer was established. Further work should use
maintainer-curated examples and review assigned board tasks independently
before considering any change to availability policy.
