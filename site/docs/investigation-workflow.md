---
description: The stages of a Twinie investigation, with inputs, outputs, code locations and abstention behaviour.
---
# Investigation workflow

![Twinie investigation workflow](public/diagrams/workflow.svg)

The workflow is implemented in `src/twinie/application/workflow.py` and recorded stage by stage by `application/execution/`. The recorded stage order is: `dataset`, `quality`, `regime`, `routing`, `discovery`, `model`, `identification`, `estimation`, `diagnostics`, `simulation`, `memory`, `persistence`. Each stage is stored with a status, so a client can poll `get_execution` (MCP) or `GET /api/executions/{run_id}` (REST) and see what actually ran.

## The human approval boundary

> **Discovery never starts on its own.** After routing, the workflow ends with status `needs_acceptance` and the message *"Review and accept routing decision …"* (`application/workflow.py`). A person (or an agent acting on a person's instruction) must call `accept_routing_decision` (REST: `POST /api/routing/decisions/{decision_id}/accept`). Assumptions such as setpoint exogeneity are only applied when the acceptance explicitly acknowledges them.

## Stages

| # | Stage | Purpose | Inputs | Outputs | Code | If it cannot proceed |
|---|---|---|---|---|---|---|
| 1 | Load telemetry | Register a dataset | CSV or simulator | `dataset_id`, fingerprint | `application/service.py`, `context/spec.py` | Upload rejected over `TWINIE_MAX_UPLOAD_MB`; unsupported columns refused unless `generic` mode |
| 2 | Assess data quality | Detect schema, missing or infinite values, out-of-range, constant or stale sensors, timestamp problems | Dataset | Status PASS / WARNING / FAIL with issues | `engine/monitoring/data_quality.py` | A FAIL leaves routing with no recommendation |
| 3 | Compare regimes | Find changed distributions or relationships between windows | Reference and current windows | STABLE / CHANGE_DETECTED / INSUFFICIENT_DATA | `engine/monitoring/regime_monitor.py` | Heuristic only ([Drift detection](drift-detection.md)) |
| 4 | Ask a question | State treatment, outcome and target value | User | Investigation request | `application/investigations.py` | Variables must exist in the dataset |
| 5 | Route | Choose a supported discovery configuration with reasons | Columns, row count, quality, regime | Routing decision with rationale, rejected candidates, assumptions | `intelligence/adaptive.py` | May return no recommendation ([NeuroRoute](neuroroute.md)) |
| 6 | Present proposal | Show configuration and assumptions | Routing decision | `needs_acceptance` | `application/workflow.py` | Run stops here until accepted |
| 7 | Human approves | Accept configuration and confirm assumptions | Person | Accepted decision | `service.accept_routing_decision` | Unconfirmed assumptions stay off |
| 8 | Run discovery | Learn a graph | Accepted configuration | Discovery report | `engine/discovery/engine.py` | `INSUFFICIENT_DATA` status |
| 9 | Construct PAG | Keep edge marks, including unresolved ones | Discovery output | Edges with endpoint marks and orientation source | `engine/discovery/models.py` | Unresolved endpoints are kept, not guessed |
| 10 | Build partial model | Turn the PAG into an ancestral model | Report | Partial SCM, checked against the report | `engine/causal_model/builder.py`, `consistency.py` | A model inconsistent with its report is refused |
| 11 | Hypotheses | Rank candidate explanations by evidence | Report, regime, identification, estimate | Hypothesis list, `confidence` is `None` | `engine/hypotheses.py` | Statuses include `inconclusive` |
| 12 | Identify | Decide whether the contrast is estimable | Model, treatment, outcome | IDENTIFIED / INSUFFICIENT_INFORMATION / UNSUPPORTED, adjustment set | `engine/identification/identifier.py` | Abstains with the blocking path |
| 13 | Estimate | Compute the effect | Identified contrast | Estimate, interval | `engine/estimation/estimator.py` | ESTIMATED / INSUFFICIENT_DATA / UNSUPPORTED with reason |
| 14 | Simulate | Paired simulator run where supported | Simulator-loaded dataset | Measured synthetic outcomes, `simulation_only: true` | `engine/simulator/intervention_simulation.py` | Refused for windows and CSV uploads |
| 15 | Save report | Persist the run | All artifacts | Saved investigation, memory entry | `application/investigations.py`, `memory/ledger.py` | Records are write-once |
| 16 | Replay | Revisit and compare saved runs | Saved runs | Comparison | `evaluation/replay/lab.py`, `compare_investigations` | n/a |

Stage 14 is a separate tool (`simulate_intervention`); the earlier integration notes state it does not run inside `run_investigation`.

## Running it

- One call: `run_investigation` (MCP) or `POST /api/investigate`.
- Background: `start_investigation` (MCP) or `POST /api/executions/start`, then poll `get_execution` or `GET /api/executions/{run_id}/events`. The live stream endpoint is `GET /api/executions/{run_id}/stream`.
- Step by step: `discover_causal_graph`, `build_partial_scm`, `identify_intervention`, `estimate_causal_effect` (see [MCP tools](mcp/tools.md)).
