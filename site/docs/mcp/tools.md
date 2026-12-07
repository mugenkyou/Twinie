---
description: Reference for every Twinie MCP tool, generated from the live server.
---
# MCP tools

This reference is generated from the server's own tool definitions (`site/scripts/generate-reference.py`), so names, descriptions and parameters cannot drift from the code. Use the page search to find a tool.

## Groups

| Group | Tools |
|---|---|
| Telemetry | `load_telemetry`, `load_factory_scenario`, `list_datasets`, `describe_dataset`, `create_window`, `set_dataset_specification`, `get_dataset_capabilities` |
| Monitoring | `assess_data_quality`, `assess_regime_shift` |
| Routing | `recommend_discovery_config`, `get_routing_decision`, `list_routing_decisions`, `accept_routing_decision` |
| Investigation | `run_investigation`, `start_investigation`, `get_execution`, `get_investigation_run`, `list_investigation_runs` |
| Step by step | `discover_causal_graph`, `get_discovery_report`, `build_partial_scm`, `identify_intervention`, `estimate_causal_effect`, `generate_hypotheses` |
| Simulation and counterfactuals | `simulate_intervention`, `fit_counterfactual`, `get_counterfactual` |
| Records and memory | `save_investigation`, `get_investigation`, `list_investigations`, `compare_investigations`, `search_causal_memory`, `get_causal_claim`, `list_memory_contradictions`, `review_causal_claim` |
| Events and snapshots | `ingest_events`, `align_events`, `create_graph_snapshot`, `compute_snapshot_stability`, `list_graph_snapshots`, `compare_graph_snapshots` |
| Recommendation | `recommend_intervention`, `get_recommendation` |

Some tools listed above may be absent from an older published `twinie-mcp` package; see [Installation](installation.md#which-version-do-you-get).

## Conventions

- All parameters are strictly typed (`StrictStr`, `StrictInt`, `StrictBool`); a wrong type is rejected.
- Tools return structured JSON. Scientific abstentions come back as normal results with a status and reason; real failures are raised as MCP tool errors.
- Example invocations are in [Example workflows](examples.md).

## Reference

<!-- include: _generated/mcp-tools.md -->
