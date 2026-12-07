---
description: Connect Twinie to Claude Desktop and Claude Code.
---
# Claude connection

## Claude Code

```bash
claude mcp add twinie -- npx -y twinie-mcp
```

or add to a project `.mcp.json`:

```json
{
  "mcpServers": {
    "twinie": {
      "command": "npx",
      "args": ["-y", "twinie-mcp"]
    }
  }
}
```

Both forms come from the repository's `docs/architecture/MCP_INTEGRATION.md`. The server behind them was verified (below); the `claude mcp add` command itself was not run for this documentation.

## Claude Desktop

Edit the Claude Desktop configuration file and add the same `mcpServers` entry:

| OS | File |
|---|---|
| Windows | `%APPDATA%\Claude\claude_desktop_config.json` |
| macOS | `~/Library/Application Support/Claude/claude_desktop_config.json` |

```json
{
  "mcpServers": {
    "twinie": {
      "command": "npx",
      "args": ["-y", "twinie-mcp"]
    }
  }
}
```

If the file already has other servers, add `twinie` beside them inside the existing `mcpServers` object. Then **quit Claude Desktop completely and reopen it**. The Twinie tools should appear in the tools menu of a new conversation. These Claude Desktop file locations and the restart step were not exercised in this environment.

### Optional environment

```json
{
  "mcpServers": {
    "twinie": {
      "command": "npx",
      "args": ["-y", "twinie-mcp"],
      "env": { "TWINIE_DATA_DIR": "C:\\Users\\you\\twinie-data" }
    }
  }
}
```

No API key is required. Do not add secrets to this file.

### Windows: `npx` not found

If Claude Desktop reports it cannot start `npx`, point it at the full path of `npx.cmd`, or wrap it: `"command": "cmd", "args": ["/c", "npx", "-y", "twinie-mcp"]`. This is a common fix for Node tools on Windows and was not tested here.

### Source checkout

```json
{ "mcpServers": { "twinie": { "type": "stdio", "command": "twinie-mcp", "args": [] } } }
```

## Verify

1. Open a new conversation and ask: *"List the Twinie tools available."* You should see tools such as `load_telemetry`, `run_investigation` and `estimate_causal_effect`.
2. Ask: *"Load the Factory Cooling Failure scenario and check data quality."* This needs the `load_factory_scenario` tool, which may be absent from an older published package; otherwise use `load_telemetry` with `source: "simulator"`.
3. If nothing appears, check the client's MCP log for the launcher's stderr ([Installation troubleshooting](installation.md#troubleshooting)).

## Verification run for this documentation

On Windows with Node 22.18 and Python 3.13, a script started `npx -y twinie-mcp` with a fresh `TWINIE_MCP_HOME`, sent the MCP `initialize` request, then `notifications/initialized` and `tools/list` over stdin. The published `twinie-mcp` 0.1.1 created its runtime environment, installed the bundled wheels, answered the handshake, and **returned 41 tools**. The repository working tree exposes {{mcp_tools}} (it adds tools that are not yet in the published package). That check confirms the launcher and server work; it does not exercise Claude Desktop itself.
