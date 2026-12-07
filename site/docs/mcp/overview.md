---
description: What the Twinie MCP server is, what an AI agent can do with it, and how it relates to the dashboard.
---
# MCP overview

## What MCP is

The Model Context Protocol (MCP) is an open protocol that lets an AI client call tools, read resources and use prompts exposed by a server. Twinie exposes its investigation engine this way so that an agent in Claude, Codex or another MCP client can run the same investigation a person would run in the dashboard.

![MCP access path](../public/diagrams/mcp-path.svg)

## What Twinie exposes

Counts below are read from the live server by `site/scripts/generate-reference.py`.

| Kind | Count | Reference |
|---|---|---|
| Tools | {{mcp_tools}} | [Tools](tools.md) |
| Resources (one fixed, three templates, one a deprecated alias) | {{mcp_resources}} | [Resources and prompts](resources-and-prompts.md) |
| Prompts | {{mcp_prompts}} | [Resources and prompts](resources-and-prompts.md) |

The server is `twinie.integrations.mcp.server` (`TwinieServer`, built on the official `mcp` Python SDK's `FastMCP`). It supports the **stdio transport** only (`server.run(transport="stdio")`). No HTTP/SSE transport is implemented, so a hosted or remote client cannot connect to it.

## Same engine as the dashboard

Every tool is a thin adapter over `TwinieService`, the same service the REST API uses. There is one implementation of each capability ([Architecture](../architecture.md)). The two processes are separate: an MCP session has its own in-memory datasets and live executions. A shared `TWINIE_DATA_DIR` shares *saved* investigations and memory, not an active `dataset_id`.

## What an agent can do

- Load telemetry (`load_telemetry`, `load_factory_scenario`) and inspect it.
- Check data quality and compare regimes.
- Ask for a discovery recommendation and, **only when the user asks**, accept it.
- Run a complete investigation, or step through discovery, partial model, identification and estimation.
- Retrieve, compare and search saved investigations and causal memory.
- Run simulator-only interventions and model-based counterfactuals.

## Human approval

`recommend_discovery_config` only proposes. `accept_routing_decision` is documented in its own description as to be called "only when the user asks", and a setpoint-tier recommendation also needs `acknowledge_setpoint_exogeneity`. `run_investigation` returns `needs_acceptance` until an accepted decision exists. An agent must not accept on its own and should report assumptions and abstentions exactly as returned.

## Credentials

The MCP server and engine need **no API keys**. The only optional variable is `TWINIE_DATA_DIR`. The launcher has its own variables ([Installation](installation.md)). The Gemini key belongs to the REST API's Copilot and is not used by MCP.

## Next

[Installation](installation.md), then [Claude](claude.md) or [Codex](codex.md).
