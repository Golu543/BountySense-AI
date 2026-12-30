# Phase 15.3 | Miner quality and capacity

Run in the public repository using the isolated setup in
[Phase 15.1](telegraph-phase151.md). Use only anonymous public topics.

```powershell
python -m pytest backend/tests/test_phase153.py -q
python -m scripts.phase153_evaluation
python -m scripts.phase153_evaluation --live
```

The offline command measures parsing. The live option calls public data
sources through the local ASGI app. It does not measure Railway, use the
Telegraph network or establish independent qualification.

## Interpretation and limits

The cache key includes the requested relationship. An encyclopedia
introduction must support the requested entity type and relationship.
For example, ask "Where is Machu Picchu?" or "When was the Berlin Wall built?"
Ambiguous people and insufficient evidence can return 422 or 404. Rules
cannot resolve all homonyms or distinguish every historical association.
Counts and measurements are source-specific. Preserve the cited Wikipedia
revision and attribution. Use a second source for disputed quantities.

"Exchange rate of USD to EUR" requests the dated indicative value calculated
from the [ECB reference feed](https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml).
Results carry the publication date. Reject future dates and data older than
three UTC calendar days. A cache hit can reuse a retrieval for 120 seconds.
Requests for current market quotes remain unsupported. See the
[ECB usage guidance](https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html).
The feed rotates, so capture the date and source values for later review.

On 29 December 2026 the frozen set of 32 queries moved from 12 to 30 parsed.
The second live run gave 27 cited answers and five expected refusals.
26 answers contained the reference marker. The Nile length differed from
the criterion, with 7,088 km in revision 1392988532 versus 6,650 km in the
fixture. Treat that as unresolved. Neither marker presence nor a working
link proves factual accuracy. The later spot-quote restriction affects
none of these prompts. Median and p95 latency were 1086 and 1578 ms.

## Registration gate

The slug bountysense-dev-research-g543 is a candidate only. Verify lifetime
availability and ownership before use. Review the [official YAML guide](https://anjoman.ai/docs/miners/yaml-config).
It defines a node-side request cap and does not specify fractional support.
The draft proposes 0.08 requests per second, one request every 12.5 seconds
if evenly paced. Check parser acceptance and actual pacing in the official
sandbox before registration. Stop if rejected, rounded, treated as unlimited
or bursty. Do not round up or disable the limit. Require a compatible
upstream pacing mechanism first.

Local production Guard with the default six searches per rolling minute,
mock provider and simulated clock admitted 6/12 at one-second intervals
and 12/12 at 12.5-second intervals. A four-request simultaneous cold burst
produced three successes and one 429. All public search paths share this
capacity. Dashboard traffic, retries, slow upstreams and concurrent callers
can still trigger 429. This is a limit test, not a guaranteed throughput
measurement. Verify real service headroom before accepting network traffic.
