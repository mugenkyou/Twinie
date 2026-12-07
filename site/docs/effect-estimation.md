---
description: Effect identification with the PAG generalised adjustment criterion, g-computation estimation, intervals and abstention.
---
# Effect estimation

## Four different things

| Step | Question | Result |
|---|---|---|
| Discovering a relationship | Are A and B linked in the graph? | An edge with marks |
| Identifying an effect | Is the requested contrast estimable from this PAG under stated assumptions? | `IDENTIFIED`, `INSUFFICIENT_INFORMATION` or `UNSUPPORTED`, plus an adjustment set |
| Estimating an effect | What is the numerical contrast? | `ESTIMATED`, `INSUFFICIENT_DATA` or `UNSUPPORTED` |
| Simulating an intervention | What happens in the simulator under a setting? | Measured synthetic outcomes ([Interventions](interventions.md)) |

## Identification

`engine/identification/identifier.py` implements the formal **generalised adjustment criterion (GAC)** for PAGs. It requires the causal paths from treatment to outcome to start with definite directed edges, then looks for an adjustment set. Total effects are the supported type (`EffectType` is `total` or `direct`). When a path is not amenable it abstains and reports which path.

## Treatment contrast

An estimate is always a contrast between a **target value** and a **baseline value** of the treatment (`target_value`, `baseline_value` in `estimate_causal_effect`). `baseline_value` is optional; the result records the baseline that was actually used. The effect is reported in outcome units per that whole contrast, not per unit.

## Estimator

`engine/estimation/estimator.py` is a conservative **outcome-regression g-computation**: it fits the outcome on the treatment and adjustment set, then predicts under the target and baseline values. Uncertainty comes from a **block bootstrap** (block length from the Politis-White rule in `block_length.py`, or a fixed rule), because telemetry is serially dependent. It refuses to extrapolate: a conditional-support check abstains when more than 25% of the contrast lies outside observed support. Two caller confirmations are required: `single_regime_confirmed` and `temporal_continuity_confirmed`.

Known limits recorded in the code and results: additive effects without interaction or spline terms, and intervals that are conditional on the adjustment set, the linear form and the data window. They do not cover hidden confounding or arbitrary misspecification.

## Validated example

The simulator's oracle gives a per-unit effect of the coolant setpoint on temperature of **-0.85** in the baseline regime and **-0.45** in the incident regime (`known_effects` in `src/twinie/evaluation/oracle/factory_cooling_failure.oracle.json`). For the contrast **coolant_setpoint 21.20 to 24.76** (a change of 3.56 L/min) the analytic true effect is 3.56 x -0.85 = **-3.026 degC**.

| Item | Value | Source |
|---|---|---|
| Dataset | `twinie-demo/data/plant_a_line02_6000.csv`, rows 0 to 5000, seed 42 | `PROGRESS.md` |
| Configuration | FCI, power-aware Fisher-Z, setpoint box ticked, both estimator confirmations | `PROGRESS.md` |
| Estimate | **-3.021** degC | `PROGRESS.md` (single run) |
| Analytic truth | **-3.026** degC | oracle coefficient x contrast |

`PROGRESS.md` also records an analytic effect of -3.026 with estimates within 0.3 for seeds 1 to 3 in the latest engineering check. Those per-seed values are not stored as a result file in `results/`, so they are reported here as an engineering note and not charted.

A broader, file-backed check is [Figure F](benchmarks.md#f-effect-estimation-validation): 42 estimates against the structural Monte Carlo oracle.

> Do not combine numbers across rows of that table. The earlier demo transcript (`docs/architecture/mcp_demo_transcript.txt`) reports an effect of -8.504 for a **different** configuration and an adjustment set containing `failure`; it is from an older 29-tool build on a 10,000-row dataset and is not a validated example.

## What it does not establish

An identified and estimated effect is a statement about the model under its assumptions. It is not a guarantee about the real system, and for synthetic data it says nothing about real equipment.
