---
description: Components, data flow, contracts and persistence boundaries of Twinie.
---
# Architecture

![Twinie architecture](public/diagrams/architecture.svg)

## One service layer, two entry points

`src/twinie/application/service.py` defines `TwinieService`. The FastAPI application (`apps/api/twinie_api/main.py`) and the MCP server (`src/twinie/integrations/mcp/server.py`) are thin adapters over it. There is one implementation of every capability, so the dashboard and an AI agent use the same causal engine. The repository's integration notes state this directly and add a test that `twinie.evaluation` is never imported by the service or the MCP server.

The API process and the MCP process are **separate processes** with separate in-memory datasets and live executions. A shared `TWINIE_DATA_DIR` makes *saved* records visible to both; it does not transfer an active `dataset_id`.

![MCP access path](public/diagrams/mcp-path.svg)

## Components

| Component | Responsibility | Source |
|---|---|---|
| React dashboard | Upload, setup, live execution, graph, estimate, replay | `apps/web` (Vite, React, TypeScript) |
| FastAPI | HTTP adapter, upload size guard, CORS, error mapping | `apps/api/twinie_api/main.py`, `schemas.py` |
| TwinieService | Orchestration, in-memory sessions, stores | `src/twinie/application/service.py` |
| Data assessment | Quality and regime checks | `engine/monitoring/` |
| NeuroRoute | Discovery-configuration recommendation | `intelligence/` |
| Causal discovery | FCI / PC with `causal-learn` | `engine/discovery/` |
| Partial causal model | Ancestral model from the PAG | `engine/causal_model/` |
| Identification | PAG generalised adjustment criterion | `engine/identification/` |
| Estimation | g-computation with block bootstrap | `engine/estimation/` |
| Hypotheses, diagnostics | Candidate explanations; conditional slope check | `engine/hypotheses.py`, `engine/diagnostics/` |
| Simulator | Synthetic factory and its private ground truth | `engine/simulator/` |
| Causal memory | Claims, evidence, contradictions | `memory/` |
| Replay, evaluation | Saved-run comparison; offline benchmarks | `evaluation/` |

## Contracts

- **Inputs** are validated with Pydantic models (`apps/api/twinie_api/schemas.py` for REST; typed tool signatures with `StrictStr`, `StrictInt` and similar for MCP).
- **Discovery output** is a `DiscoveryReport` whose edges carry endpoint marks (`TAIL`, `ARROW`, `CIRCLE`), `direction_status` and `orientation_source` (`engine/discovery/models.py`).
- **Identification output** is an `InterventionIdentificationResult` with a status and, when identified, an adjustment set.
- **Estimation output** carries `ESTIMATED`, `INSUFFICIENT_DATA` or `UNSUPPORTED`. Estimates with an interval carry an evidence label (`OBSERVATIONALLY_IDENTIFIED` on uploads, `SIMULATOR_ONLY` on known synthetic lineage); older persisted records may have no label.

## Execution sequence

See [Investigation workflow](investigation-workflow.md). Each stage is written to an execution record as it starts and finishes.

## Error handling

- REST: service errors map to HTTP statuses (`_STATUS` in `main.py`); request validation errors return `422` with a `detail` body; `503` is returned when the Copilot is unavailable.
- MCP: tool failures are raised as MCP tool errors (`_tool_errors` in `server.py`). Protocol traffic uses stdout; causal-learn output is redirected to stderr.
- Scientific abstention is **not** an error: it is a normal result with a status and reason.

## Persistence boundaries

| Held in memory (per process) | Persisted under `TWINIE_DATA_DIR` |
|---|---|
| Loaded datasets and windows; live executions | Saved investigations, investigation runs, counterfactuals, routing decisions, experiments, causal memory |

A page refresh clears the dashboard workspace; upload the CSV again. On a free Render plan the data directory resets when the instance restarts ([Deployment](deployment.md)).

## Authentication

The FastAPI app defines no authentication. Treat it as a trusted-network service. The Copilot key is read only from server environment variables.
