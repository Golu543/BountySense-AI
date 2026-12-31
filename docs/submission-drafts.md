# Mission 09 submission drafts

Working draft for the [dashboard](https://anjoman.ai/dashboard/submit).
Check the [rules](https://anjoman.ai/dashboard/hackathon/season-2/part-2/rules)
before submission. Confirm entrant, team, eligibility and consent privately.
Target deadline supplied by the entrant is 1 January 2027 at 23:59 UTC.
External evidence remains pending. No submission or public comment was made.

## Dashboard fields

1. **Project name** — BountySense AI
2. **GitHub repository** — [Golu543/BountySense-AI](https://github.com/Golu543/BountySense-AI).
   Reviewed public revision and CI link pending.
3. **Working links and reviewer access** — [Dashboard](https://loving-magic-production.up.railway.app/),
   [health](https://loving-magic-production.up.railway.app/health),
   [readiness](https://loving-magic-production.up.railway.app/ready) and
   `POST /miner/v1/search` with a flat JSON query. Read-only GETs are
   public. Live POSTs can cost credits. Use offline reproduction unless
   testing is authorized. No reviewer secrets required. New deployment pending.
4. **Demo link** — [pending public, captioned recording and access check].
5. **Mission** — 09 Personal Agent, Miners / Providers, Sepolia target,
   `WEB_SEARCH_GENERAL`, slug `bountysense-dev-research-g543`.
   [Registration 7843](https://devnode.telegraphprotocol.com/api/miners/7843/validation)
   is rejected, 0/5 answered. Activation pending.
6. **Contribution inventory** — A React dashboard, FastAPI miner, GitHub
   reward and competition checks, SQLite usage controls, structured public
   lookups, evidence extraction and citation ranking, Docker packaging,
   regression fixtures, independent offline split and operator tooling.
   The [MIT license](../LICENSE) covers project code. Third-party material
   retains its own terms. See [source attribution](telegraph-submission.md#attribution).
7. **Consumption claims** — No verified network consumption, independent
   users, paid deliveries, uptime, cost per delivery or earnings claimed.
   The operator's previous Railway group returned two HTTP successes in five.
8. **MCP usage evidence** — [Client setup](telegraph-mcp.md) reviewed.
   Startup, tool discovery, genuine mission call, accounting and direct
   delivery evidence pending. A local fixture is ineligible as usage proof.
9. **How to run** — Follow [Windows setup](../README.md#quick-start-on-windows),
   build the dashboard and use [the reviewer commands](telegraph-submission.md#offline-reviewer-checklist)
   in a clean environment. Run the combined host for the synthetic dashboard.
10. **Reproduction and tests** — 1,229 backend tests, seven offline benchmarks,
    34 dashboard tests and Docker smoke checks passed locally. Frozen synthetic
    cases improved from 30/48 supported to 48/48, with 24/24 negative cases
    refused in the final run. Holdout included 12 supported and six refused.
    Live quality of this revision is pending.
11. **Short public summary** — BountySense AI helps developers decide which
    open-source opportunities deserve time. It surfaces reward statements,
    assignment and competing work, links to original sources and discloses
    gaps. Developers can also check release history and research metadata.
    A lead does not guarantee payment.
12. **Updates and independent testing** — [Mission thread](https://github.com/telegraphprotocol/bounties/issues/197).
    Specific progress permalinks, new reviewer results, revision, deployment,
    validation and sanitized evidence links pending.

## Recording sequence and English narration

Use a clean recording profile. Keep credentials, personal information,
wallets and raw logs off screen. Label synthetic data throughout.
The following is a rehearsal until verifiable footage is available.

**0:00–0:25** Show the dashboard, demo label and a sample issue.

> Before I invest an evening in a GitHub issue, I want to know who
> advertised the reward, whether the work is available and whether someone
> already has a pull request open. BountySense AI brings those checks
> together. I'm using sample data here so you can repeat the same review.

**0:25–0:55** Open the evidence drawer, original issue link and held results.

> Here I can compare the advertised amount with its source and inspect
> assignment and competing activity. An incomplete timeline stays visible.
> If a lead is held back, I can see why. I would still ask the maintainer
> to confirm the terms before starting work. An empty list only tells us
> what this particular search could verify.

**0:55–1:25** Show the architecture and an offline API response.

> The same backend exposes a search endpoint for agents. A structured
> question can go directly to a public data source. For a broader question
> the service can use an index. It checks the date, the subject and the
> relationship in a passage before returning an answer, a source and a
> short brief. It never opens arbitrary links returned by the index.

**1:25–1:55** Show a synthetic multiple-actor case and a conflicting control.

> In this example, one person designed a building and somebody else
> opened it. The passage tells us which credit belongs to which person.
> Now compare that with two incompatible credits. Here the service
> declines to answer. A reviewer can check the refusal and the successful
> citation using the same local test suite.

**1:55–2:30** Show the holdout, actual validation state and guide. If later
authorized, insert genuine MCP footage with UTC, route, result and matched
accounting. Update the narration only from verified records.

> Our local holdout had twelve answerable cases and six negative controls.
> The service answered twelve and declined six. Those were simulated
> sources. Our previous production check got two successful responses
> out of five, and independent validation rejected the registration.
> The guide separates those results, gives the exact reproduction commands
> and lists the live checks still needed. That distinction matters when
> deciding whether to rely on an agent.

## Draft GitHub comment

> /submit BountySense AI | Mission 09 Personal Agent | Miners / Providers
>
> I built [BountySense AI](https://github.com/Golu543/BountySense-AI) to
> help developers inspect advertised rewards, competing work and source
> evidence. It also checks software releases and publication metadata.
> The provider targets `WEB_SEARCH_GENERAL` on Sepolia. Registration
> 7843 is currently rejected. The [review guide](https://github.com/Golu543/BountySense-AI/blob/main/docs/telegraph-submission.md)
> distinguishes synthetic evaluation from production results.
> Reviewed revision, deployment, validation update, demo, independent review
> and MCP delivery with accounting proof [pending].

Confirm the existing claim, current submission syntax and 72-hour progress
update requirement before posting. The dashboard submission is separate.

## Evidence record for each approved run

| Item | Value |
|---|---|
| UTC start/end, environment, reviewer consent, revision and deployment ID | Pending |
| Test group or MCP client, version, network, tool, intent and approved limit | Pending |
| Sanitized case identifier, request ID, provider, ranked or direct route | Pending |
| HTTP status, latency, answer grade, checked source and publication date | Pending |
| Errors, exclusions, limits, retry guidance and remaining uncertainties | Pending |
| Matched delivery ID, accounting reference, unit, charge and protocol fees | Pending |
| Redacted links to recording, CI, independent report and validation | Pending |

Use the [production checklist and cost method](telegraph-submission.md).
Keep private records separate from public proof. Review provider terms and
retain contributor credit, revision and license notices for reused excerpts.

An earlier development sample returned 11 factual responses,
one empty partial review and one clarification in 13 requests. Median latency
was 1.116 s. That earlier revision passed 965 backend tests and seven offline
benchmarks. These figures describe local development only.
