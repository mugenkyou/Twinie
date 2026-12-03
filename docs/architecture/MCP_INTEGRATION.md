# MCP integration and methodology upgrade

Twinie already exposed an MCP server (`twinie.integrations.mcp`) that is a thin adapter over `TwinieService`, the
same service the HTTP API uses. This change made it installable on its own as `twinie-mcp` and brought in four
scientific capabilities from an earlier reference implementation that Twinie did not have.

## One service, two transports

```
MCP client ── twinie-mcp ──┐
                           ├── TwinieService ── engine (simulator, discovery, SCM, identification, estimation)
web app ───── FastAPI ─────┘        │
                                    └── investigation store, routing decisions, causal memory, execution records
```

`packages/twinie-mcp` is a launcher only (`twinie_mcp.main` calls `twinie.integrations.mcp.server.main`). There is
one implementation of every tool. `twinie.evaluation` is never imported by the service or the MCP server (enforced
by a test).

## Install and configure

```bash
pip install . ./packages/twinie-mcp    # twinie (the engine) is not on PyPI, so install both from this checkout
twinie-mcp                              # stdio server; also: python -m twinie_mcp
```

```json
{ "mcpServers": { "twinie": { "type": "stdio", "command": "twinie-mcp", "args": [] } } }
```

`TWINIE_DATA_DIR` selects where investigations, routing decisions and causal memory are stored. Protocol traffic
uses stdout; logs and causal-learn output go to stderr.

## Tools

Telemetry and monitoring: `load_telemetry`, `list_datasets`, `describe_dataset`, `create_window`,
`assess_data_quality`, `assess_regime_shift`. Simulation: `simulate_intervention`. Routing:
`recommend_discovery_config`, `get_routing_decision`, `list_routing_decisions`, `accept_routing_decision`.
Investigation: `run_investigation`, `get_investigation_run`, `list_investigation_runs`. Step by step:
`discover_causal_graph`, `get_discovery_report`, `build_partial_scm`, `identify_intervention`,
`estimate_causal_effect`. Records and memory: `save_investigation`, `get_investigation`, `list_investigations`,
`compare_investigations`, `search_causal_memory`, `get_causal_claim`, `list_memory_contradictions`,
`review_causal_claim`. The reference's `investigate_failure` is Twinie's `run_investigation` (same orchestration,
with routing acceptance and persistence), so it was not added a second time.

The output of a real MCP client (`scripts/mcp_demo.py`) running one investigation through the installed
`twinie-mcp` command is in `docs/architecture/mcp_demo_transcript.txt`.

## What was added

| Capability | Where | Notes |
|---|---|---|
| Paired intervention simulation | `engine/simulator/intervention_simulation.py`, `FactorySimulator.run_paired`; service `simulate_intervention`; MCP tool; `POST /api/datasets/{id}/simulations` | Same seed, per-stage random streams (common random numbers). Returns measured synthetic outcomes with deltas and `simulation_only: true`. Only a dataset loaded from the simulator has a scenario; windows and CSV uploads are refused. `run()` output is unchanged (hash-checked before and after). |
| Regime-boundary evidence | `engine/discovery/windows.py`; `known_boundary_positions` on `discover_causal_graph` and `POST /api/discovery` | Positions are row offsets into the dataset being discovered, between rows (0..n). A boundary strictly inside is "crossed"; one at an end is not. Omitted positions report the assessment as unavailable, which does not mean the data is homogeneous. Evidence is provenance only: it never changes the graph, the report's limitations or the model id. |
| SCM/report graph check | `engine/causal_model/consistency.py`, used by `SessionRegistry.register_scm` | The SCM's ancestral specs are projected back to edges and must equal the report's edges, endpoint marks included. A tampered SCM is refused. |
| Regime evaluation | `evaluation/discovery/benchmark.py` (`run_regime_evaluation`, richer `score_discovery_report`), `scripts/evaluate_regime_discovery.py` | Pre-shift, post-shift and full-transition windows scored against the simulator's latent projection. |
| Gate-isolation evaluation | `evaluation/estimation/effect_evaluation.py` (`run_gate_isolation_evaluation`), `scripts/evaluate_gate_isolation.py` | Hand-built PAG fixtures; kept apart from discovery-based results. |

## Evaluation results (synthetic data only)

Software tests passing says the code behaves as specified. It does not say the causal methods are accurate. These are
separate measurements.

**Regime-specific discovery** (`results/regime_discovery_evaluation.json`; seeds 42, 43, 44; 400 rows; no setpoint
tiers). Mean adjacency F1 against the latent-projected truth:

| Window | FCI/KCI (8 variables) | PC/Fisher-Z (7 variables, no `failure`) |
|---|---|---|
| pre-shift | 0.53 | 0.80 |
| post-shift | 0.63 | 0.84 |
| full transition | 0.58 | 0.79 |

Directed-edge recall was 0.000 in every window and track, and directed precision is undefined (no fully directed
edge was returned), so these runs recover adjacencies but resolve no orientations. The two tracks use different
variable sets and are not directly comparable. Re-running with the same seeds reproduces the reference
implementation's committed results exactly, metrics and per-run discovered edges.

**Gate isolation** (`results/gate_isolation_evaluation.json`; fixtures, not discovery): one numerical estimate
(machine-load setpoint to temperature, absolute error 0.119 against the simulator do-contrast), one out-of-support
abstention (coolant setpoint) and one stationarity-not-confirmed abstention.

Not re-run here: the discovery-based (end-to-end) effect evaluation. `results/effect_evaluation.json` predates this
change and is unchanged.

## Limitations

- Everything above is synthetic. Nothing here validates Twinie on real industrial equipment.
- `simulate_intervention` is a simulator experiment, not an estimate from observational data, and aggregates across
  any configured regime transition. It does not run inside `run_investigation`.
- Boundary evidence is available on direct discovery calls, not as an input to `run_investigation`.
- The reference's discovery-report windows (`start_row`/`end_row` inside the report), report fingerprint and full
  `consistency.py` were not ported. Twinie handles windows as child datasets and already hashes model identity.
- The reference's 1,742-line effect-evaluation module was not adopted; only its gate-isolation idea was.
