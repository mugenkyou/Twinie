---
description: Connect Twinie to Codex with the CLI or config.toml.
---
# Codex connection

> **Verification status.** The Codex CLI was not installed in the environment where this page was written, so the `codex` commands below were **not run**. The form comes from the repository's own `docs/architecture/MCP_INTEGRATION.md` and was checked against OpenAI's [Codex MCP documentation](https://developers.openai.com/codex/mcp). The Twinie server itself was verified separately ([Claude connection](claude.md#verification-run-for-this-documentation)). Check `codex mcp --help` if your version differs.

## CLI

```bash
codex mcp add twinie -- npx -y twinie-mcp
```

The `--` separates Codex's flags from the launcher command. To pass environment variables use `--env NAME=value` before the `--`:

```bash
codex mcp add twinie --env TWINIE_DATA_DIR=/path/to/twinie-data -- npx -y twinie-mcp
```

## Configuration file

Codex reads MCP servers from `config.toml` (user level `~/.codex/config.toml`, or a project-scoped `.codex/config.toml` for trusted projects). Add:

```toml
[mcp_servers.twinie]
command = "npx"
args = ["-y", "twinie-mcp"]

[mcp_servers.twinie.env]
TWINIE_DATA_DIR = "C:/Users/you/twinie-data"
```

The top-level table name is `mcp_servers` with an underscore. `command` is required; `args` and `env` are optional. `TWINIE_DATA_DIR` is optional.

## Local source checkout

```toml
[mcp_servers.twinie]
command = "twinie-mcp"
args = []
```

This needs `twinie` and `twinie-mcp` installed into an environment whose `twinie-mcp` is on `PATH` ([Installation](installation.md)). Use the absolute path to the executable if it is not.

## Use it

Start a Codex session and ask it to use the Twinie tools. A first request that exercises the server:

> Load the Factory Cooling Failure scenario, check data quality, then recommend a discovery configuration for coolant_setpoint to temperature. Do not accept anything until I confirm.

## Troubleshooting

| Symptom | Check |
|---|---|
| Server not listed | `config.toml` key is `mcp_servers`; restart Codex |
| Startup timeout on first use | First run installs Python dependencies; run `npx -y twinie-mcp` once in a terminal and wait |
| `npx` not found | Node.js 18+ not on `PATH` for the process Codex launches |
| No tools | Read the launcher's stderr; check Python 3.11+ ([Installation](installation.md)) |

Do not put real API keys in `config.toml` that you commit. Twinie's MCP server needs none.
