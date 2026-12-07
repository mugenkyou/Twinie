---
description: Benchmark results for Twinie discovery and estimation on synthetic simulator data, with sources and limits.
---
# Benchmark results

> **Synthetic data only.** Every number on this page comes from the Twinie factory simulator, whose true structure is known. These results say how methods behave on that simulator. They do not establish performance on real industrial data. Read [Benchmark methodology](benchmark-methodology.md) for metric definitions and [Benchmark limitations](benchmark-limitations.md) before drawing conclusions.

Figures and tables are generated from machine-readable files by `site/scripts/generate-benchmark-figures.py`. Nothing is typed in by hand.

| Source artifact | What it contains |
|---|---|
| `results/discovery_reliability.json` | 8 discovery configurations, simulator seeds 42, 43, 44, pre-shift and post-shift windows (6 windows), 200 bootstrap draws, structural Monte Carlo oracle |
| `results/sweep/sweep_fisherz_full.csv` | Power-aware Fisher-Z grid: 180 cells, 360 rows (background knowledge off and on), sample sizes 400/1000/2000/5000, seeds 0 to 4, noise and setpoint-tracking scales 0.5/1/2 |
| `results/effect_evaluation.json` | 8 treatment contrasts with FCI + KCI, seed 42, 10 oracle repeats |

## Discovery configurations compared (seeds 42-44)

All rows share the same seeds, windows and oracle. They do **not** share a sample budget: `kci400` uses 400 sampled rows because KCI cost grows quickly with n, while the Fisher-Z variants use every row in the window (`rcit`, `fz_all_tiers`, `fzp_*`). Read the comparison as "default configuration versus alternatives", not as a controlled test of the independence test alone.

<!-- include: _generated/bench-reliability.md -->

"True links" are of the 9 direct links in the simulator's latent projection. "Extra links" are returned adjacencies not in that skeleton. Source: `results/discovery_reliability.json`, `summary` and `discovery` records; reproduce with `python -m twinie.evaluation.discovery_reliability --seeds 42 43 44 --out results/discovery_reliability.json`.

### A. True versus extra edges

![True versus extra edges for each configuration](public/benchmarks/a_true_vs_extra_edges.png)

<p class="cap"><strong>What was tested:</strong> mean number of discovered adjacencies per window, split into true links and extra links. <strong>Data:</strong> simulator seeds 42, 43, 44; pre- and post-shift windows. <strong>Metric:</strong> an edge is true if its endpoints are adjacent in the latent projection of the true graph. <strong>Reading it:</strong> the KCI default and the Fisher-Z variant without the power gate return few edges and almost no extra ones, but miss many true links (recall 0.41 and 0.65). The power-aware variants find all 9 true links and add 9, 4 or 1.3 extra links depending on the threshold. <strong>Limit:</strong> one simulated structure, three seeds, unequal sample budgets.</p>

### B. Precision and recall

![Skeleton precision versus recall](public/benchmarks/b_precision_recall.png)

<p class="cap"><strong>What was tested:</strong> the same configurations as A on skeleton precision and recall. Blue points use KCI/RCIT, amber points use Fisher-Z variants. <strong>Reading it:</strong> the configurations sit on a trade-off. No configuration here has both precision and recall near 1; the strictest power-aware threshold (δ=0.20) comes closest (precision 0.873, recall 1.0, F1 0.932) but also has a 27.8% incompatible-orientation rate in the artifact. <strong>Limit:</strong> the thresholds are evaluated on the same simulator family that defines the truth; a held-out run exists at <code>results/discovery_reliability_heldout.json</code> and is not plotted here.</p>

### D. Threshold sensitivity

![Metrics against min_detectable_effect](public/benchmarks/d_threshold.png)

<p class="cap"><strong>What was tested:</strong> power-aware Fisher-Z with setpoint tiers at δ = 0.05, 0.10, 0.20, where δ is <code>min_detectable_effect</code>, the smallest standardised partial coefficient the test must be able to detect before it may delete an edge. <strong>Reading it:</strong> a larger δ deletes more edges, raising precision (0.50, 0.69, 0.87) while recall stays at 1.0 here. <strong>Limit:</strong> three thresholds, three seeds. The engine default is 0.05.</p>

### H. Runtime

![Discovery runtime per window](public/benchmarks/h_runtime.png)

<p class="cap"><strong>What was tested:</strong> mean discovery time per window (log scale), measured in the same run on the same machine, so the bars are comparable with each other. <strong>Reading it:</strong> KCI and RCIT take about 11 to 12 s per window at the budgets used; Fisher-Z variants take under 1 s. <strong>Limit:</strong> absolute times depend on hardware and on the row budget, which is not equal across bars (see above).</p>

## Fisher-Z sample-size and background-knowledge sweep

Source: `results/sweep/sweep_fisherz_full.csv` (also `.json`, `.md`), produced by `scripts/benchmark_sweep.py`. Each row is the mean of 45 runs (5 seeds x 3 noise scales x 3 tracking scales). Method: `fisherz_power` under FCI at the default δ.

<!-- include: _generated/bench-sweep.md -->

### C. Sample-size sensitivity

![Edges, extra links and true links against sample size](public/benchmarks/c_sample_size.png)

<p class="cap"><strong>What was tested:</strong> power-aware Fisher-Z at 400, 1000, 2000 and 5000 rows, no background knowledge. <strong>Reading it:</strong> at 400 to 2,000 rows the method returned all 28 possible adjacencies in every run (9 true, 19 extra), which is no information. At 5,000 rows it returned about 18 (9 true, about 9 extra). It is only informative with roughly 4,000 or more rows, while the dashboard's default sample budget is 400 (<code>PROGRESS.md</code> lists this as a gap). <strong>Limit:</strong> mean of 45 runs per point; noise and tracking scale barely changed the result and this is not explained.</p>

### E. Orientation accuracy

![Orientation accuracy and unresolved edges with and without background knowledge](public/benchmarks/e_orientation.png)

<p class="cap"><strong>What was tested:</strong> the fraction of edges whose direction is correct, and the number of unresolved edges, with and without setpoint background knowledge. <strong>Reading it:</strong> orientation accuracy was 0 without background knowledge (every edge keeps circle endpoints) and about 0.22 with it (0.235 at 5,000 rows). Unresolved edges fall from 28 to 15 at 400 to 2,000 rows. <strong>Limit:</strong> the gain is supplied by a user-confirmed assumption about the two setpoints, not discovered from data. Edges kept as unresolved are not counted as correct.</p>

## Effect-estimation validation

### F. Effect-estimation validation

![Estimated versus oracle effect](public/benchmarks/f_effect_validation.png)

<p class="cap"><strong>What was tested:</strong> for configuration <code>fzp_d05_tiers</code> (power-aware Fisher-Z, δ=0.05, setpoint tiers) with the implied-null gate on, each point is one pair-window where the pair is causal in truth and an estimate was reported (42 points). The x axis is the structural Monte Carlo oracle (200,000 draws, common random numbers); the y axis is the g-computation estimate; both axes are symmetric-log. <strong>Reading it:</strong> estimates lie on the identity line; the median absolute relative error is 0.4% and 35 of 42 intervals cover the oracle value. <strong>Limit:</strong> coverage of 35/42 (83%) is below nominal 95%; the estimator recovered 42 of 72 effects that are identifiable in truth and abstained on the rest. Data and seeds as above, synthetic only.</p>

The smaller KCI-based evaluation in `results/effect_evaluation.json` (seed 42, 8 requested contrasts) produced **1 estimate, 1 identification abstention and 6 estimator abstentions**. That is reported as is: with the default KCI configuration most requested effects could not be supported. See [Hypotheses and abstention](hypotheses.md).

## Engineering observations from `PROGRESS.md`

These come from one dataset (`twinie-demo/data/plant_a_line02_6000.csv`, rows 0 to 5,000, seed 42) and one run per row, recorded by hand in `PROGRESS.md` on 2026-12-09. They are **not** in a result file, so they are not charted and should not be combined with the tables above.

| Configuration | Edges | True links found | Extra links |
|---|---:|---:|---:|
| KCI, 400 rows | 4 | 4/9 | 0 |
| KCI, 1000 rows | 4 | 4/9 | 0 |
| Power-aware Fisher-Z, 5000 rows | 18 | 9/9 | 9 |
| Fisher-Z, 5000 rows, setpoint background knowledge | 18 | 9/9 | 9 |

- KCI missed every link into `temperature` in this run, and raising the sample size from 400 to 1,000 did not help.
- The setpoint option removed a spurious edge between the two setpoints on one seed (7).
- Seven definite arrows were oriented using setpoint background knowledge; all leave a setpoint.
- `PROGRESS.md` states that `min_detectable_effect=0.5` gave 8 edges, 8 of 9 true and 0 extra. **This could not be reproduced from the stored results**: the artifacts cover δ of 0.05, 0.10 and 0.20, and the sweep used the default. Treat that line as an unverified observation.

## Incomplete: KCI sweep

The KCI grid of `scripts/benchmark_sweep.py` was started and **stopped**. `results/sweep/kci.log` is empty and there is no KCI sweep CSV. This documentation therefore has no KCI sample-size or noise sweep and does not draw one. Where KCI appears (A, B, H), it is the single `kci400` configuration from the reliability run.

## Not charted, and why

- **G. Drift detection.** No result file scores drift detection against known change points ([Drift detection](drift-detection.md)).
- **Panel H across methods at equal budget.** Not measured under equal conditions.
