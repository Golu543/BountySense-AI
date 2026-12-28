# BountySense AI 0.5.0 local preview

Extract the three new files at the v0.4.0 project root. Use the existing virtual environment and v4 requirements. Run from the root in PowerShell.

```powershell
python -m pytest backend/tests -q
python -m uvicorn backend.app.api.advanced:app --host 127.0.0.1 --port 8001
```

Open http://127.0.0.1:8001/docs and send `{}` to POST /v2/search. This uses Python and TypeScript, one page per strategy and language, 10 checks and one timeline page per check. Only use on localhost. The v4 entry point still runs v4.

Each query searches either the bounty label or the word bounty in titles. Query counts are unique within each query. Duplicate hits count cross-query repetitions by GitHub issue ID. Separate issues reposting the same task may still appear. The service interleaves query results before the v4 evidence and repository prioritization step. Coverage is limited to sampled pages even when partial is false. Partial indicates pending or incomplete checks or warnings within that sample. A scan allows up to eight search requests and 30 timeline requests. Avoid concurrent or repeated runs when rate limited.

Held rows include a title and detail. A missing qualifying amount means the parser found no acceptable evidence. A mention alone can come from a proposal, an ambiguous phrase or a nonqualifying author. Multiple amounts and title mismatches need manual review. Always check the original issue, eligibility, assignment and payment terms. No payout is guaranteed.

The v2 report is local JSON. See the [Phase 6 MCP probe and Miner design](telegraph-phase6.md). No provider endpoint is deployed. GitHub tests use synthetic responses.
