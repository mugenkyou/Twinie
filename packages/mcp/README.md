# twinie-mcp

Thin Node.js launcher for the [Twinie](https://github.com/mugenkyou/Twinie) MCP server (stdio). It installs the bundled Python `twinie` engine and `twinie-mcp` package into an isolated virtual environment and forwards stdio traffic directly to the Python MCP server (`twinie.integrations.mcp`).

## Requirements

- **Node.js** 18+
- **Python** 3.11+ (or [`uv`](https://docs.astral.sh/uv/) on `PATH`)

## Quick start

Run directly without installing globally:

```bash
npx -y twinie-mcp
```

Or install it and invoke the `twinie-mcp` CLI command:

```bash
npm install -g twinie-mcp
twinie-mcp
```

On first launch, `twinie-mcp` creates an isolated Python virtual environment in your user cache directory, installs the bundled `twinie` and `twinie-mcp` wheels along with their Python dependencies, and starts the stdio MCP server. Subsequent launches reuse the cached runtime.

To pre-install the Python runtime without starting the stdio loop (useful before adding it to an MCP client with a short startup timeout):

```bash
npx -y twinie-mcp --setup
```

Diagnostic logs are written strictly to `stderr`; `stdout` is reserved for MCP JSON-RPC traffic.

## Client configuration

### Claude Code

CLI:

```bash
claude mcp add twinie -- npx -y twinie-mcp
```

Or in `.mcp.json` / `~/.claude.json`:

```json
{
  "mcpServers": {
    "twinie": {
      "command": "npx",
      "args": ["-y", "twinie-mcp"],
      "env": {
        "TWINIE_DATA_DIR": "/path/to/twinie-data"
      }
    }
  }
}
```

### Codex

CLI:

```bash
codex mcp add twinie -- npx -y twinie-mcp
```

Or in `~/.codex/config.toml`:

```toml
[mcp_servers.twinie]
command = "npx"
args = ["-y", "twinie-mcp"]

[mcp_servers.twinie.env]
TWINIE_DATA_DIR = "/path/to/twinie-data"
```

> On Windows, if your MCP host does not resolve `.cmd` shims automatically, set `"command": "cmd"` and `"args": ["/c", "npx", "-y", "twinie-mcp"]` (or `command = "cmd"`, `args = ["/c", "npx", "-y", "twinie-mcp"]` in TOML).

## Environment variables

| Variable | Description |
|---|---|
| `TWINIE_DATA_DIR` | Directory where saved investigations, routing decisions, and causal memory are stored (defaults to `~/.twinie/data` when installed). |
| `TWINIE_PYTHON` | Path to a Python >= 3.11 interpreter to use when creating the isolated runtime. |
| `TWINIE_RUNTIME_DIR` | Override directory for the isolated Python virtual environment. |
