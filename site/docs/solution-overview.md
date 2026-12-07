---
description: What Twinie provides, and the verified state of each feature.
---
# Solution and features

Twinie turns factory telemetry into a causal investigation: a graph, an effect estimate when supported, and a record of the evidence behind it.

## Features and verified state

"Engine-tested" means automated Python tests cover it. "Browser-checked" means it was exercised in the dashboard. Status comes from the repository's own `PROGRESS.md` (checked 2026-12-09) and the code; see [Known limitations](limitations.md).

| Feature | Source | State |
|---|---|---|
| Telemetry upload and quality assessment | `engine/monitoring/data_quality.py` | Implemented; browser-checked |
| Regime comparison | `engine/monitoring/regime_monitor.py` | Implemented; heuristic thresholds ([details](drift-detection.md)) |
| Method routing (NeuroRoute) | `intelligence/adaptive.py`, `routing.py` | Implemented; rule-based, not learned |
| Causal discovery (FCI, PC) | `engine/discovery/engine.py` | Implemented; accuracy depends on configuration |
| Partial causal model | `engine/causal_model/builder.py` | Implemented |
| Identification (PAG-GAC) | `engine/identification/identifier.py` | Implemented |
| Estimation (g-computation, bootstrap) | `engine/estimation/estimator.py` | Implemented; abstains when unsupported |
| Hypotheses | `engine/hypotheses.py` | In the working tree, not yet committed at time of writing |
| Paired intervention simulation | `engine/simulator/intervention_simulation.py` | Implemented; simulator only |
| Observed-row counterfactuals | `engine/causal_model/counterfactual.py` | Implemented; model-conditional |
| Causal memory, replay lab | `memory/`, `evaluation/replay/lab.py` | Implemented; buttons not clicked in the last browser check |
| REST API | `apps/api/twinie_api/main.py` | {{api_operations}} operations |
| MCP server | `integrations/mcp/server.py` | {{mcp_tools}} tools, {{mcp_resources}} resources, {{mcp_prompts}} prompts |
| Gemini Investigation Copilot | `apps/api/twinie_api/copilot.py` | Off unless `GEMINI_API_KEY` is set on the API server |

## The dashboard

![Twinie welcome screen](public/images/00_welcome.png)

![Execution studio showing live investigation stages](public/images/02_execution_studio.png)

![Identification and estimate screen](public/images/05_identification_estimate.png)

<p class="cap">Screenshots are the repository's own files in <code>docs/screenshots/</code> and may predate the most recent UI changes.</p>

## What Twinie does not do

- It does not prove causation from observational data. Every result states the assumptions it rests on.
- It does not use ground truth. The simulator's oracle is kept separate and used only for evaluation ([Factory simulator](factory-simulator.md)).
- A language model never establishes a causal claim. The optional Copilot explains engine output; the engine decides.
