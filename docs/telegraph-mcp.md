# Telegraph MCP on Windows

## What is installed

Static check on 31 December 2026. VS Code, the Codex extension, Codex CLI,
Node 24.11.1 and npm 11.6.2 are present. The workspace and Copilot
configurations pin `@telegraphprotocol/telegraph-protocol-mcp@2.4.4`.
The public [2.4.4 package](https://registry.npmjs.org/@telegraphprotocol%2Ftelegraph-protocol-mcp/2.4.4)
and [2.4.5 package](https://registry.npmjs.org/@telegraphprotocol%2Ftelegraph-protocol-mcp/2.4.5)
both declare Node 20 or later and contain a stdio entry point. The version
pin is compatible on paper. No server was started, no tool was invoked and
no startup failure was established. No upgrade or personal settings change
was made.

| Client | Configuration and status |
|---|---|
| [VS Code native agent chat](https://code.visualstudio.com/docs/agents/reference/mcp-configuration) | Workspace `.vscode\mcp.json` under `servers.telegraph`. Requires access to the native agent tools and workspace trust. |
| [Codex CLI and VS Code extension](https://developers.openai.com/codex/mcp) | Share `%USERPROFILE%\.codex\config.toml` or trusted project configuration. No default `mcp_servers.telegraph` entry found. The VS Code JSON alone does not configure Codex. |
| [Copilot CLI](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-mcp-servers) | `%USERPROFILE%\.copilot\mcp-config.json` under `mcpServers.telegraph`. CLI absent from PATH. |

## Later discovery, without an ask

1. Use a trusted shell and a clean account context with no payment credentials
   or wallet attached. Check paths with the commands below. Starting npx may
   fetch and run the pinned package. Review and authorize that separately.
   Listing tools needs no API key. Disable automatic tool approval.
2. In native VS Code use **MCP: List Servers**, select **telegraph**, then
   **Start** and **Show Output**. Inspect the agent tool picker without
   calling any tool. If `npx` cannot spawn on Windows, the absolute Node
   command below avoids shell shims. Check the output for trust, PATH,
   registry access, timeouts and stdio errors before changing versions.
3. For Codex, after permission to edit personal settings, merge the following
   single entry into the user TOML. Check for duplicates first. Keep secrets
   and wallet material out of project files. The small example limits apply
   to a possible later test and confer no permission to spend.

```powershell
Get-Command node.exe,npx.cmd,codex
node.exe --version
npm.cmd --version
Test-Path 'C:\Program Files\nodejs\node_modules\npm\bin\npx-cli.js'
```

```toml
[mcp_servers.telegraph]
command = 'C:\Program Files\nodejs\node.exe'
args = ['C:\Program Files\nodejs\node_modules\npm\bin\npx-cli.js', '-y', '@telegraphprotocol/telegraph-protocol-mcp@2.4.4']
startup_timeout_sec = 60
tool_timeout_sec = 90
# Only for separately approved account use, with a privately injected key
# env_vars = ["TELEGRAPH_API_KEY"]

[mcp_servers.telegraph.env]
TELEGRAPH_MCP_TRANSPORT = "stdio"
TELEGRAPH_ALLOW_AGENT_DEPOSIT = "false"
TELEGRAPH_MAX_ASK_USD = "0.05"
TELEGRAPH_DAILY_LIMIT_USD = "0.05"
TELEGRAPH_MAX_BUDGET_USDC = "50000"
TELEGRAPH_PAYMENT = "escrow"
TELEGRAPH_KEY_PAYMENT = "escrow"
```

4. Run `codex mcp list` to check registration. Restart Codex, run `codex`
   in the project and enter `/mcp` in its interactive prompt. Confirm a
   successful handshake and tools including `telegraph_find_intents`,
   `telegraph_intent`, `telegraph_find_miners`, `telegraph_ask` and
   `telegraph_ask_miner`. A config listing alone proves no handshake.
   Stop here for discovery. A tool call, even a free lookup, can use the network.

## Only after explicit approval of network, account, price and total exposure

Follow the [official MCP guide](https://anjoman.ai/docs/using/mcp-server)
and [server source](https://github.com/telegraphprotocol/telegraph-mcp).
`TELEGRAPH_API_KEY` switches to Anjoman account billing and can debit real
funds. A devnode URL alone cannot establish that account traffic is Sepolia.
For a Sepolia-only requirement, verify an already authorized testnet wallet
environment without that API key, `TELEGRAPH_URL=https://devnode.telegraphprotocol.com`,
`TELEGRAPH_CHAIN_ID=11155111` and matching RPC, escrow contract and test
currency. Stop if any detail or the allowed funding mode is uncertain.
This guide assumes no deposits, transfers, wallet creation or key export.

Use one client and a persistent shared `TELEGRAPH_HOME` for daily accounting.
Zero disables the dollar limits. The example caps a single ask and the UTC
day at USD 0.05 each, with a 50,000 micro-USDC request budget. Verify remaining
allowance, actual price and account-side controls. Stop if the price exceeds
approval. Keep agent deposits disabled and reject all additional tool calls.

After separate network approval inspect `telegraph_intent` and the current
`WEB_SEARCH_GENERAL` schema and eligible providers. After spending approval
review the actual tool arguments before approving exactly one ranked
`telegraph_ask`. An example for a developer checking a dependency is

```json
{
  "intent": "WEB_SEARCH_GENERAL",
  "params": {"query": "What is the latest GitHub release of pallets/flask?"},
  "max_budget_usd": 0.05
}
```

Stop after one attempt, including partial or timed-out responses. Check
accounting before considering another request. Save the sanitized tool
result, UTC time, ID, network, provider, route, sources, cost and matched
account history or receipt. Use an authorized read-only account view.
A ranked result can come from a different provider. Only after activation
and separate approval use `telegraph_ask_miner` for a direct request to
the confirmed slug. Correlate its delivery with miner logs. Record buyer
consumption and provider earnings independently. Discovery, HTTP success
and a payment challenge prove neither delivery nor settlement.
