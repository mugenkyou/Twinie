---
description: Paired simulator interventions, observed-row counterfactuals, and how each is labelled.
---
# Interventions and counterfactuals

Twinie keeps three kinds of "what if" apart, with different evidence labels.

| Kind | Tool / route | Evidence class | Needs |
|---|---|---|---|
| Observational estimate | `estimate_causal_effect`, `POST /api/estimates` | `OBSERVATIONALLY_IDENTIFIED` (uploads) or `SIMULATOR_ONLY` (known synthetic lineage) | Identified contrast |
| Paired simulator run | `simulate_intervention`, `POST /api/datasets/{dataset_id}/simulations` | `SIMULATOR_ONLY` | A dataset loaded from the simulator |
| Observed-row counterfactual | `fit_counterfactual`, `POST /api/counterfactuals` | `MODEL_BASED_COUNTERFACTUAL` | A registered estimate, a zero-based `reference_row`, `assumptions_confirmed: true` |

## Paired simulator runs

`engine/simulator/intervention_simulation.py` runs the simulator twice with the same seed and per-stage random streams (common random numbers), once as baseline and once with a `do()` setting. Only the actionable controls are permitted, within configured bounds: `machine_load_setpoint` (0.10 to 1.00) and `coolant_setpoint` (5.0 to 40.0 L/min). The result reports baseline and intervention means for temperature and failure rate with deltas, and `simulation_only: true`. Windows and CSV uploads are refused because they have no scenario. It runs outside `run_investigation`, and aggregates over any configured regime transition.

## Observed-row counterfactuals

`engine/causal_model/counterfactual.py` fits the outcome mechanism on all rows except the reference row, compares **linear, hinge and quadratic** response forms on held-out data, and predicts the row's outcome under a changed treatment with the row's additive disturbance held fixed. The interval is conditional on the selected form (199 bootstrap draws in the evaluation). It returns `UNSUPPORTED_EFFECT` with a reason when the estimate is unsupported.

An internal 30-seed experiment (`docs/experiments/UNIFIED_CAUSAL_ENGINE_EVALUATION.md`) reports mean absolute errors of 0.011 (linear truth), 0.020 (hinge) and 0.0115 (quadratic) with interval hits of 28/30, 27/30 and 28/30. The same report states that 28/30 does not establish 95% calibration, and that a mixed hinge and quadratic truth gave only 3/30 coverage with the production interval.

## Limits

- The additive, invariant disturbance assumption is a modelling assumption. Report it with every prediction.
- Neither interval accounts for hidden confounding, serial dependence or arbitrary misspecification.
- All evaluation data are synthetic.
