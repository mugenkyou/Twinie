# twinie-mcp

The Twinie MCP server, installable on its own. It is a thin launcher: the tools, resources and prompts live in
`twinie.integrations.mcp` and call the same application service as the HTTP API, so an MCP client and the web
app see the same datasets, routing decisions, investigations and causal memory.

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
