---
description: The synthetic factory simulator, its structural equations, hidden variables, regimes and private ground-truth oracle.
---
# Factory simulator

`src/twinie/engine/simulator/simulator.py` (`FactorySimulator`) is a structural causal model of one factory unit. It exists so that Twinie can be evaluated against a **known** causal structure. Configuration lives in `config/simulator.yaml` (and `src/twinie/configs/simulator.yaml` for the scenario generator).

## Structural equations

From `GroundTruthSpec` in `engine/simulator/ground_truth.py` (coefficients in `config/simulator.yaml`):

```text
machine_load_setpoint = clip(Normal(0.60, 0.20), 0.10, 1.00)
coolant_setpoint      = clip(Uniform(10, 35), 5, 40)   # piecewise-constant, adjusted at random times
machine_load          = clip(1.0 * machine_load_setpoint + Normal(0, 0.03), 0.10, 1.00)
coolant_flow          = clip(1.0 * coolant_setpoint + Normal(0, 0.25), 5, 40)
temperature           = clip(45 + 65 * machine_load - coolant_coeff(t) * coolant_flow + Normal(0, 0.75), 20, 115)
vibration             = clip(0.60 + 5.5 * machine_load + Normal(0, 0.12), 0.1, 8.5)
pressure              = clip(35 + 110 * machine_load + Normal(0, 0.50), 10, 180)
internal_stress       = max(0, 2.5 * machine_load + 0.55 * vibration + 1.0 * pressure/100 + Normal(0, 0.25))   # hidden
failure               ~ Bernoulli(sigmoid(-2.8 + 1.6 * (internal_stress - 4.8)))
```

## Features

- **Setpoint tracking.** Load and coolant flow follow their setpoints with small noise (gain 1.0). This near-copy relationship is why the two setpoints are almost perfectly correlated with their measured values (in the first sweep row, `tracking_scale` 0.5, the setpoint-to-measurement correlations are 0.9968 and 0.9997), which makes conditional independence testing hard.
- **Hidden variable.** `internal_stress` drives `failure` and is never in the observable table. It is the hidden common cause that makes the unmeasured-variable hypothesis real.
- **Operating regimes.** At `regime_shift_timestep` (5,000) `coolant_coeff` drops from **0.85** to **0.45** (`coolant_coefficients` in the config): a coolant pump degradation event.
- **Events.** Shift changes every 480 steps, maintenance every 2,000 steps, random coolant setpoint adjustments (probability 0.015 per step). The event log is separate from the telemetry (`get_event_log`).
- **Sensor noise.** Gaussian, per sensor (`sensor_noise` in the config); the sweep varies `noise_scale` and `tracking_scale` over 0.5, 1.0 and 2.0.
- **Seeds.** Everything derives from `random_seed` (42 by default) through `numpy.random.default_rng`; intervention runs use per-stage streams.
- **Faults and interventions.** `run_paired` runs baseline and `do()` variants for [intervention simulation](interventions.md).

## Ground-truth oracle

The simulator exposes only the observable columns (`OBSERVABLE_COLUMNS`) from `run()`. Ground truth is a separate object (`get_ground_truth()` returning `SimulatorGroundTruth`) used for evaluation. For the canonical scenario the oracle is stored in `src/twinie/evaluation/oracle/factory_cooling_failure.oracle.json`, marked `PRIVATE`.

True parents in that oracle:

| Variable | Parents |
|---|---|
| `machine_load` | `machine_load_setpoint` |
| `coolant_flow` | `coolant_setpoint` |
| `temperature` | `machine_load`, `coolant_flow` |
| `vibration`, `pressure` | `machine_load` |
| `internal_stress` (hidden) | `machine_load`, `vibration`, `pressure` |
| `failure` | `internal_stress` |

Projecting out the hidden variable leaves **9 direct links** among the 8 observed variables. That is the "true links" count in the [benchmarks](benchmarks.md).

## Separation rules

1. Discovery receives only observed telemetry.
2. Ground truth is held separately and is never fed to discovery, routing or hypotheses (the generator script states that tests enforce this).
3. Benchmark metrics compare discovered results against the known structure afterwards.
4. Synthetic results do not establish real-world industrial performance.
