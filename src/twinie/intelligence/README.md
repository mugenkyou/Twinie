# intelligence/

Goal: pick the analysis pathway (discovery settings, sample budget, estimator, whether to analyse at all) from data quality and regime evidence, and record every choice.

## Implemented

`routing.py`, **rule-based, not adaptive** (Phase 3):
- `route_discovery(...)` returns a `RouteDecision`: the selected `DiscoveryConfig` (or none), the rationale, the rejected alternatives with reasons, and the assumptions and limitations. The rules come from the Phase 2 evidence on one simulated structure.
- `known_estimate_caveats(...)` returns evaluation-derived limits the estimator cannot see itself, such as interval under-coverage for `machine_load_setpoint`.
- Exposed through `POST /api/routing/discovery` and the dashboard's Discovery page.
- Advisory only. It never runs analyses, never overrides identification or abstention, and never assumes setpoint exogeneity unless the caller confirms it. It reads only observable evidence and does not import the simulator oracle or the evaluation harnesses.

## Planned, not implemented

| Planned module | Purpose | NeuroRoute pattern it adapts |
|---|---|---|
| `adaptive_router/` | Score candidate configurations from accumulated evidence instead of fixed rules | `routing/router.py` (`Router.rank`/`route`, per-component scores) |
| `confidence/` | Turn quality, regime, PAG-uncertainty and support diagnostics into one evidence level | `verification/verifier.py` |
| `regime_detection/` | Find regime boundaries automatically; today the caller supplies windows | none |
| `analysis_policies/` | Named policies (conservative, exploratory) as weights and hard limits | `routing/router.py` `POLICY_WEIGHTS`; `routing/strategies.py` `RuleStrategy` |
| `fallback/` | When a pathway abstains, try the next supported one within explicit limits | `escalation/policy.py` `EscalationState` |

Rules carried over: every route is explained, limits are checked before each attempt, and stop reasons are explicit. The deterministic engine keeps the last word.

See `docs/architecture/MIGRATION_REPORT.md` §5.
