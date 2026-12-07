---
description: Current capabilities, known gaps and planned improvements for Twinie, with their verification status.
---
# Roadmap

Statuses: **Implemented** (code and tests), **Partial**, **Planned** (stated in `PROGRESS.md` "Next" or a documented gap, not built), **Unverified**.

## Current capabilities

| Capability | Status |
|---|---|
| FCI/PC discovery with KCI, Fisher-Z, power-aware Fisher-Z | Implemented |
| NeuroRoute with human acceptance | Implemented (rule-based) |
| PAG identification and g-computation estimation with abstention | Implemented |
| Edge orientation provenance and "How to read this graph" panel | Implemented |
| MCP server and npm launcher | Implemented; published 0.1.1 exposes 41 tools |
| REST API | Implemented |
| Hypothesis generation | Partial: in the working tree, uncommitted at time of writing |
| Replay lab, causal memory, one-question run | Unverified in the browser (engine tests cover them) |

## Planned (from `PROGRESS.md`, 2026-12-09)

1. Re-run the full Python suite and check the new graph panels in a browser.
2. Warn or change the default sample budget: power-aware Fisher-Z needs roughly 4,000 or more rows but the setup default is 400.
3. Run the KCI grid if KCI numbers are wanted (the stored run was stopped).
4. Accept any CSV (generic mode in the app; the API already has `generic`).
5. Commit the branch.

## Other gaps worth tracking

- Synthetic-to-real validation: none exists.
- Confidence-interval calibration across response shapes: not established ([Interventions](interventions.md)).
- A drift-detection benchmark against known change points.
- Workspace persistence across page refresh.
- A publish of `twinie-mcp` that includes `load_factory_scenario` and `generate_hypotheses`.
