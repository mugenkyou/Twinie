# intelligence/

Goal: pick the analysis pathway (discovery settings, sample budget, whether to analyse at all) from data quality, regime and evaluation evidence, and record every choice.

## Implemented

- `adaptive.py`, **adaptive and deterministic** (Phase 5), used by `TwinieService.route`:
  - `decide(RoutingInputs, memory)` gates on data quality, regime fit and the engine's minimum rows and failure events. It then checks the eligibility of every supported configuration, giving a reason for each rejection, and ranks the eligible ones with ordered rules.
  - The decision states whether it is sufficiently supported, which assumptions only the user can confirm, and which inputs are missing.
  - `regime_fit(...)` checks a dataset against recorded regime checks: single regime, spans a detected change, or unknown.
  - Causal memory is attached as context and never changes the decision.
  - See `docs/architecture/PHASE5_ADAPTIVE_INTELLIGENCE.md`.
- `routing.py`, the **fixed Phase 3 rules**:
  - `route_discovery(...)` is kept as the evaluation baseline and is reported in each decision as `fixed_router_selected`.
  - `known_estimate_caveats(...)` returns evaluation-derived limits that the estimator cannot see itself.
- Decisions, acceptances and discovery outcomes are stored write-once under `<data>/routing/` and exposed through the REST API, the MCP tools and the dashboard's Discovery page.

Advisory only. Nothing here runs an analysis, overrides identification or abstention, or enables setpoint exogeneity. The router reads only observable evidence; it does not import the simulator oracle or the evaluation harnesses.

## Planned, not implemented

| Planned module | Purpose |
|---|---|
| `confidence/` | Combine quality, regime, PAG uncertainty and support diagnostics into one evidence level |
| `regime_detection/` | Find regime boundaries automatically; today the caller supplies windows |
| `fallback/` | When a pathway abstains, try the next supported one within explicit limits |
