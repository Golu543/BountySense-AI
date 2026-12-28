# Phase 6 | Telegraph connectivity and provider decision

Checked 27 December 2026 on Windows PowerShell 5.1, Node 24.11.1 and npm 11.6.2.
The local API remains v0.5.0. The probe is a separate MCP client. It does not
turn FastAPI into a Miner or attach a server to an editor session.

## Local startup

The editor connection and the MCP server process have independent startup states. Verify tool discovery in the intended client. Keep paid tools disabled.

* [VS Code](https://code.visualstudio.com/docs/agents/run/manage-mcp-servers)
  reads the editor entry from `.vscode/mcp.json` under `servers.telegraph`.
* [Codex](https://developers.openai.com/codex/mcp/) has its own
  `[mcp_servers.telegraph]` table in `~/.codex/config.toml` or a trusted
  project's `.codex/config.toml`. When configuring access,
  restrict `enabled_tools` to the five public metadata tools below.
* [Official server](https://github.com/telegraphprotocol/telegraph-mcp)
  uses `npx -y @telegraphprotocol/telegraph-protocol-mcp@latest`.
  [npm metadata](https://registry.npmjs.org/@telegraphprotocol%2ftelegraph-protocol-mcp/2.4.4)
  showed latest 2.4.4, Node >=20 and bin `dist/index.js`. Retain the exact
  version pin. The probe resolves npx.cmd on Windows and pipes stdio. A bare
  interactive terminal can enter CLI mode. Never append setup to this check.

For an optional local probe, run from the project root. Create
`.vscode/mcp.json` with this entry if missing, preserving other servers.

```json
{"servers":{"telegraph":{"type":"stdio","command":"npx","args":["-y","@telegraphprotocol/telegraph-protocol-mcp@2.4.4"]}}}
```

```powershell
.\venv\Scripts\python.exe scripts/telegraph_probe.py
.\venv\Scripts\python.exe -m pytest -q
```

The first command requires network access and may populate npm's cache.
It checks a fixed launch definition, limits inherited environment variables,
disables npm lifecycle scripts and bounds initialization to 120 seconds and
subsequent exchanges to 30 seconds each. It fails closed on schema drift,
protocol errors or rate limits. Wait before retrying a 429. The second command
uses synthetic transcripts for MCP and makes no live MCP requests.

Live stdio negotiated 2025-06-18. Discovery returned eight tools. Only
`telegraph_intent` was called. The other public metadata tools were
`telegraph_find_intents`, `telegraph_find_miners`, `telegraph_ranking` and
`telegraph_docs`. Account inspection (`telegraph_account`) and paid calls
(`telegraph_ask`, `telegraph_ask_miner`) were skipped. The server exits after
the probe. Tool visibility alone does not grant permission to use a tool.

## Decision on Mission 09

[Mission 09](https://github.com/telegraphprotocol/bounties/issues/197)
includes employment research and current information. Our target user is a
developer deciding which public GitHub issues merit manual review. Compare
against manual GitHub search on time to shortlist, evidence accuracy and
missed eligible issues. Record the user's acceptable latency and budget
before claiming any improvement.

The [public node](https://devnode.telegraphprotocol.com/engine/v1/intents/WEB_SEARCH_GENERAL)
reported active judgment intent WEB_SEARCH_GENERAL. MCP reported 32 miners
and no ranking yet. Counts can change. The catalogue check found no named
GitHub or bounty intent. A single-source Wikipedia provider appeared in the
node listing. Specialization is plausible but listing alone proves neither
quality nor acceptance of this use case.

The required input is a string named `query`. Outputs are a written
`answer`, a list of cited `sources` and a one-sentence `brief` of at most
80 characters. The current strict AdvancedSearch input rejects query and its
ranked report lacks this answer contract. General live queries include topics
outside GitHub. Do not claim this intent until representative blind tests
demonstrate coverage. If scope is too narrow, retain the specialist feature in
the personal agent and evaluate a genuinely broader search provider separately.

## Proposed serving boundary (not implemented)

1. Keep MCP discovery out of the request path. A Telegraph node would call a
   dedicated HTTPS POST /miner/v1/search. Only expose this route and a minimal
   readiness check. Use TLS, request-size and per-client quotas, strict input
   validation and a bounded worker pool. Treat issue text as untrusted data.
2. Translate explicitly supported constraints into AdvancedSearch. Never
   forward arbitrary URLs or query operators. Share the existing scan, review
   and rank functions through a service layer with the local API. Keep the
   GitHub token server-side and use public-only data and least privilege.
3. Enforce a shared GitHub quota and concurrency gate across workers. The
   current process-local lock and individual HTTP timeouts cannot guarantee
   an overall deadline for up to 8 search and 30 timeline calls. Use a
   cancellable total budget below the node deadline, limit each request to
   remaining time and honor Retry-After/reset. Coalesce identical public
   scans, cache with short expiry and timestamp, and isolate user preferences.
4. Render only evidence-backed review candidates with original issue links.
   Preserve checked time, coverage, conflicts, unchecked counts and uncertainty
   in the answer. Zero ranked means none qualified in the reviewed sample.
   Never imply a guaranteed payout or use held issues to fill a shortlist.
   Cite only observed sources. Fail explicitly on unsupported queries, invalid
   upstream data (502), local saturation (429), exhausted upstream quota
   (503) or deadline (504). Never turn outages into a successful empty search.
5. Track request ID, schema version, latency percentiles, availability, cost,
   evidence precision, citation validity and partial rates without raw prompts,
   tokens or personal details. Test new languages, stale and contradictory
   offers, duplicates, zero results, unrelated current events, throttling and
   deadlines. Compare with a manual baseline and keep redacted live evidence
   separate from fixtures. Roll back on evidence or availability regression.

## Registration gates for a later authorized phase

* [YAML](https://anjoman.ai/docs/miners/yaml-config) requires version "1",
  kind miner, unused lifetime kebab-case slug containing a letter, name and
  base_url. Supply a reachable public HTTPS API. Use semantics.supported_intents
  and routable endpoints with path, external_path, method, description and
  intents. Describe query under params.body.required with name, type string,
  intents and description. Keep input_schema and output_schema at root if
  used. Avoid undeclared fields. Align canonical names across all declarations.
  Keep credentials out of public YAML. If needed, install upstream auth via
  the owner-bound dashboard flow after registration.
* [Registration](https://anjoman.ai/docs/miners/miner-registration) uses
  dashboard validation, real sandbox calls, IPFS pinning and a wallet
  transaction. Manual equivalent is registerMiner(yamlUrl, yamlHash,
  feeAddress, minPriceUsdc, supportedIntents). Host stable IPFS or HTTPS
  YAML, hash the exact bytes with SHA-256 (0x prefix), provide an EVM payout
  address, minimum 10000 micro-USDC and a nonempty unique list of exact
  case-sensitive canonical intents. WEB_SEARCH is only a family. Confirm
  canonical status on chain before any future transaction. Sepolia gas and a
  test USDC bond are required. The first intent costs 1 in bond, each further
  through nine adds 0.10, then 0.07 each across registrations per miner.
  Recheck live terms before proceeding. The docs flag the standalone public
  validation URL as returning 404.
* [Activation](https://anjoman.ai/docs/miners/miner-validation) requires
  node retrieval, hash and schema checks and passing every declared intent.
  Up to five questions per intent, at most 40% unanswered and at least 60%
  of graded questions passing rounded up. Judgment scoring normally requires
  the midpoint between bad and good anchors. Liveness-only results do not
  establish quality. Validation allows 90 seconds per response, with one
  retry after 10 seconds for connection failures or 5xx. Check
  GET /api/miners/{registrationId} for active and the /validation subresource
  for details. Independently test actual routing before claiming service.
* [Part 2 rules](https://anjoman.ai/dashboard/hackathon/season-2/part-2/rules)
  require official entry, distinct qualifying work, independent tests per
  Miner and intent, at least 70/100 overall and 24/35 intelligence quality.
  Include licensed sources, network, access, serving costs, reliability,
  new inputs, failure cases, a 2-5 minute demo or accessible equivalent and
  reproducible real mission usage via an approved MCP installation. This
  metadata probe alone does not establish that evidence. Follow issue
  progress rules if claimed and submit through the official website by
  1 January 2027 at 23:59 UTC. No submission or registration was made.
