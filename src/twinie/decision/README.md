# decision/ — planned, not implemented

No code here yet, and no `__init__.py`.

| Planned module | Purpose |
|---|---|
| `interventions/` | Describe candidate interventions on setpoints (the only variables the simulator's `do()` accepts today) |
| `identification_gate/` | Refuse to recommend anything whose effect is not `IDENTIFIED` and `ESTIMATED` by `twinie.engine` |
| `recommender/` | Rank identified, estimated interventions by effect and CI |
| `safety/` | Operating-limit checks (reuse `twinie.engine.telemetry.schema.OperatingLimitsConfig`) |
| `explanations/` | Plain-language report of the evidence chain and its assumptions |

Constraint inherited from CausalTwin: Twinie never operates equipment. Recommendations are advisory and analyse observational data only.

Do not build the recommender yet. The correlation trap is now guarded, but on the bundled simulator the engine identifies no non-zero causal effect (all IDENTIFIED results are implied zeros), so there is nothing trustworthy to recommend. See `docs/experiments/2026-12-02_correlation_trap_investigation.md` §6–7.
