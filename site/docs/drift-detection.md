---
description: How Twinie compares operating regimes, and the heuristic nature of its drift checks.
---
# Drift detection

`engine/monitoring/regime_monitor.py` compares a **reference window** and a **current window** that the caller names explicitly (`assess_regime_shift` in MCP, `POST /api/datasets/{dataset_id}/regime` in REST). Statuses are `STABLE`, `CHANGE_DETECTED` and `INSUFFICIENT_DATA`.

## What is computed

Per variable: a shift in the mean, a change in the standard deviation and a Kolmogorov-Smirnov statistic. Per variable pair: a change in Pearson correlation. Default thresholds from `RegimeMonitorConfig`:

| Check | Default threshold |
|---|---|
| Mean shift | 0.50 |
| Standard-deviation change | 0.35 |
| KS statistic | 0.15 |
| Correlation change | 0.20 |

## What it does not claim

The module states that these are **heuristic effect-size thresholds**: no p-values and no multiple-comparison correction are computed, so testing many variables and pairs raises false-positive risk. A correlation change is not a causal change. Discovery does not use the monitor to split regimes; the caller must supply a single-regime window.

## What was observed

In the dashboard check recorded in `PROGRESS.md`, the monitor detected the change after row 5000 of the canonical scenario, where the simulator's cooling coefficient drops from 0.85 to 0.45. That is a single synthetic dataset. There is no benchmark artifact in `results/` that scores drift detection against known change points across seeds, so this documentation **does not chart drift detection** (benchmark panel G is not supported by the data).
