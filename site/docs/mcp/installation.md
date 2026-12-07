---
description: Install the Twinie MCP server with npx, or from a source checkout.
---
# MCP installation

## Prerequisites

- **Node.js 18 or later** (the npm package declares `"engines": {"node": ">=18"}`).
- **Python 3.11 or later**, or `uv`. The launcher needs one of them.
- Network access on first run to create the environment (see below).

## npm launcher (recommended)

```bash
npx -y twinie-mcp
```

`twinie-mcp` is published on npm (latest 0.1.1 when this page was written). The package contains the Node launcher (`packages/mcp/bin/twinie-mcp.js`, `packages/mcp/src/launcher.js`) and two bundled Python wheels (`twinie` and `twinie-mcp`, in `dist/wheels/`). On first run the launcher:

1. finds a Python 3.11+ interpreter (`TWINIE_PYTHON`, else `python`/`python3`), or uses `uv`;
2. creates a virtual environment under its runtime directory;
3. installs the bundled wheels and their dependencies (`mcp`, `causal-learn`, `numpy`, `pandas` and others) into it;
4. starts the stdio server.

So the **launcher does start the Python server for you, but it does install dependencies from the network on first run**, which can take minutes. Progress goes to stderr; stdout carries only protocol messages.

Run `npx -y twinie-mcp` yourself only to warm the environment. An MCP client starts it itself, and the process waits for JSON-RPC on stdin.

### Launcher environment variables

| Variable | Purpose |
|---|---|
| `TWINIE_PYTHON` | Path to a Python 3.11+ interpreter to use |
| `TWINIE_RUNTIME_DIR` | Exact directory for the runtime virtual environment |
| `TWINIE_MCP_HOME` | Parent directory; the runtime goes in `<home>/runtime` |
| `TWINIE_DATA_DIR` | Where saved investigations, routing decisions and memory are stored |

## From a source checkout

`twinie` (the engine) is not on PyPI, so install both distributions from the checkout:

```powershell
.\.venv\Scripts\python.exe -m pip install . .\packages\twinie-mcp
twinie-mcp            # stdio server; also: python -m twinie_mcp
```

Client configuration for this form uses the installed command instead of `npx`:

```json
{ "mcpServers": { "twinie": { "type": "stdio", "command": "twinie-mcp", "args": [] } } }
```

## Which version do you get?

The npm package bundles wheels built at publish time, so it can lag the repository. Tool counts on this site come from the **repository working tree**. To see what an installed server exposes, list its tools from your client or run the handshake in [Verification](#verification).

## Verification

Any MCP client can verify the install by listing tools after connecting. A raw check from Node sends `initialize`, `notifications/initialized`, then `tools/list` over stdin/stdout. The result of that check for this documentation is recorded on [Claude connection](claude.md#verification-run-for-this-documentation).

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| "TWINIE_PYTHON … is not a valid Python >= 3.11" | The override points to an older interpreter |
| Message asking you to install Python 3.11+ or `uv` | Neither found on `PATH`; install one or set `TWINIE_PYTHON` |
| "has no pip … Install python3-venv or uv" | Debian/Ubuntu without `python3-venv` |
| Long first start | Dependencies installing; watch stderr |
| Client shows the server as failed | Run `npx -y twinie-mcp` in a terminal to read the error |
