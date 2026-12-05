# twinie-mcp

The Twinie MCP server, installable on its own. It is a thin launcher: the tools, resources and prompts live in
`twinie.integrations.mcp` and use the same application service code as the HTTP API. Each process has its own
in-memory datasets and active runs. Set the same `TWINIE_DATA_DIR` to share saved routing decisions,
investigations and causal memory; load a dataset separately in each process before analyzing it.

## Recommended: npm launcher (no repo clone required)

```bash
npx -y @twinie/mcp
```

See [`packages/mcp/README.md`](../mcp/README.md) for Codex and Claude Code configuration examples.

## From a repository checkout (Python directly)

```bash
pip install . ./packages/twinie-mcp    # run from the repo root; twinie (the engine) is not on PyPI, so install both
twinie-mcp                              # stdio server, started by an MCP client
python -m twinie_mcp                    # same thing
```

Client configuration (stdio):

```json
{ "mcpServers": { "twinie": { "type": "stdio", "command": "twinie-mcp", "args": [] } } }
```

Set `TWINIE_DATA_DIR` to choose where investigations, routing decisions and causal memory are stored.
Protocol traffic uses stdout; logs go to stderr. See the repository README for the tool list.

For a guided analysis, call `run_investigation` first, show the routing decision and ask the user to accept it.
Only then call `accept_routing_decision` and rerun with the accepted id and any user-confirmed assumptions.
Use `start_investigation` and poll `get_execution` when stage progress is useful; fetch the completed result
with `get_investigation_run` using the returned run id.
