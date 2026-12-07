---
description: How Twinie's benchmark metrics are defined and how unresolved orientations are scored.
---
# Benchmark methodology

## Data and truth

Each run generates synthetic telemetry from the simulator with a stated seed, gives discovery the **observed columns only**, then compares the result against the simulator's structure, which is held in a separate ground-truth object ([Factory simulator](factory-simulator.md)). The comparison target is the **latent projection** of the true graph onto the observed variables: the 9 direct links among the 8 observed variables.

Effects are scored against an **oracle**: a structural Monte Carlo `do()` contrast with 200,000 draws and common random numbers (`meta.oracle` in `results/discovery_reliability.json`).

## Metrics

Adjacency (skeleton) metrics ignore direction. An edge counts if its two endpoints are adjacent in the true latent projection.

| Metric | Definition |
|---|---|
| True positives (TP) | Returned adjacencies that are true links |
| False positives (FP) | Returned adjacencies that are not true links ("extra links") |
| False negatives (FN) | True links not returned |
| Precision | TP / (TP + FP) |
| Recall | TP / (TP + FN); equals TP / 9 here |
| F1 | 2 x precision x recall / (precision + recall) |
| False discovery rate | FP / (TP + FP) = 1 - precision |
| Adjacency accuracy | Jaccard index of the returned and true adjacency sets: TP / (TP + FP + FN) (`adjacency_accuracy` in the sweep) |
| Orientation accuracy | Correctly directed edges / TP (sweep: `orientation_correct`, `orientation_accuracy`). Circle or undirected marks count as not correct |
| Unresolved-edge count | Returned edges with at least one circle endpoint |
| Fully oriented rate | Share of true links returned with a definite, correct direction (reliability run) |
| False definite ancestral claims | Definite arrows that contradict the true graph |
| Structural Hamming distance (SHD) | Sweep: FP + FN + (TP - correctly oriented), from `evaluation/discovery/sweep.py` |

## Unresolved orientations

An undirected, partially directed or circle-endpoint edge is **never counted as a correct directed edge**. For example, with background knowledge off the sweep returns 28 edges, 9 of them true, with orientation accuracy 0 and SHD 28 (19 extra edges plus 9 true but unoriented). Wrong-direction edges are tracked separately (`wrong_direction_edges`, `incorrectly_oriented_true_edges`), so an unresolved edge is distinguished from an incorrect one.

SHD is computed only where both graphs are comparable. In `results/regime_discovery_evaluation.json` the mean SHD is `null` for every track, so no SHD is reported from that file. Comparing FCI/KCI with PC/Fisher-Z there is also flagged by the file itself: the two tracks use different variable sets (`variable_sets_match`), so their metrics are not directly comparable.

## Effect metrics

Identification is scored against truth: false identification (identified in discovery but not identifiable in truth), false abstention (identifiable in truth but not estimated), wrong-sign claims, median absolute relative error, and whether the bootstrap interval covers the oracle. "Implied null" effects (zero in truth because there is no causal path) are tracked so that a zero is not reported as a finding.

## Reproduction

```powershell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -m twinie.evaluation.discovery_reliability --seeds 42 43 44 --out results/discovery_reliability.json
.\.venv\Scripts\python.exe scripts/benchmark_sweep.py --help
```

`scripts/reproduce_validation.sh` regenerates every result file cited by `docs/experiments/SCIENTIFIC_VALIDATION.md` and takes about two hours on a laptop (its own comment). Regenerate the site figures afterwards with `python site/scripts/generate-benchmark-figures.py`.
