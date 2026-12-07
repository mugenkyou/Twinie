---
description: Why correlation in industrial telemetry is not enough to decide what caused a change.
---
# Problem

Industrial telemetry shows which signals change together. It does not show what caused the change.

Take a machine that starts overheating. In the same period the coolant flow changes, the machine load changes, and pressure and vibration drift. Several different stories fit those trends equally well.

## Three explanations for one trend

1. **Reduced cooling.** Less heat is removed, so temperature rises.
2. **Increased machine load.** More work produces more heat, and also moves pressure and vibration.
3. **An unmeasured variable.** Something no sensor records affects several signals at once.

These are alternative causal explanations. They are not conclusions. A dashboard can display the temperature curve; it cannot decide among the three, because the data alone does not separate them without assumptions about the structure that generated it.

## Why it matters

| Role | The question that correlation cannot answer |
|---|---|
| Process engineers | Which setpoint should be changed to bring temperature down? |
| Reliability engineers | Is the failure driven by load, cooling or something upstream? |
| Maintenance teams | Which intervention is worth scheduling? |
| Operations managers | Is it safe to act on this explanation? |
| Industrial data scientists | Which model assumptions does a claimed effect rest on? |

Acting on a correlation that is not causal wastes a maintenance window or hides the real problem.

## What Twinie does about it

Twinie treats the question as an investigation with explicit stages: assess the data, compare operating regimes, choose a discovery method with a human in the loop, learn a graph that keeps unresolved directions, then decide whether the requested effect is identifiable before estimating it. When the data cannot support an answer it says so. See [Solution](solution-overview.md) and [Investigation workflow](investigation-workflow.md).

> The example above is the one used by the project's own demonstration, the synthetic **Factory Cooling Failure** scenario. See [Synthetic dataset](synthetic-dataset.md).
