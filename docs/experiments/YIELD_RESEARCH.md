# Discovery stability and identification yield: experiments

Runner: `python -m twinie.evaluation.yield_research --seeds 42 43 44` (about 3 minutes). Raw output: `results/yield_research.json`.
Every variant is **experimental**. No default and no identification gate changed: the same identifier and estimator ran on each graph, so differences in yield come from the discovered graph only. Synthetic factory plant, pre-shift window (5000 rows), 3 seeds, 56 ordered variable pairs per window. Ground truth is read only by the evaluation code.

| Variant | Rows used | Edges | Skeleton precision / recall | Identified pairs (of 56) | Identified and truly causal | Identified with an invalid adjustment set | Null pairs claimed causal by the estimate | False definite ancestral claims |
|---|---|---|---|---|---|---|---|---|
| primary (FCI, power-aware Fisher-Z, setpoint tiers, all rows) | 5000 | 18 | 0.50 / 1.00 | 27 | 7 | 0 | 0 (0 of 3 seeds) | 0 |
| cap 400 rows | 400 | 27 | 0.33 / 1.00 | 14 | 7 | 0 | 1 in 1 of 3 seeds | 5 |
| cap 1500 rows | 1500 | 27 | 0.33 / 1.00 | 14 | 7 | 0 | 1 in 1 of 3 seeds | 5 |
| cap 400 / 1500, autocorrelation correction off | 400 / 1500 | 27 | 0.33 / 1.00 | 14 | 7 | 0 | 1 in 1 of 3 seeds | 5 |
| window straddling the regime shift | 5000 | 18 | 0.50 / 1.00 | 27 | 7 | 0 | 0 | 0 |
| lag-1 copies added (generic path) | 4999 | 29-31 | not scored (no truth for lag nodes) | 28 | 7 | 0 | 0 | not scored |

Numbers were identical across the three seeds except where stated (edges 29/31/30 for the lagged track; the one null-pair false claim in seed 43).

## What this shows

- **Sample caps hurt, and 400 and 1500 rows are indistinguishable.** With a cap, the power-aware test keeps nearly every adjacency (27 of 28 possible) because it cannot power a 0.05 standardised coefficient on so few rows; precision drops from 0.50 to 0.33, half the identified pairs disappear (27 to 14), and 5 false definite ancestral claims appear. Turning the autocorrelation correction off changed nothing, so that is not the cause. Using all rows of the regime window remains the better route; this matches the routing rule already in place.
- **Identified yield does not come from more truth.** Identified-and-truly-causal stays at 7 in every variant. The extra identified pairs in the primary and lagged runs are null pairs, which the estimator then reported as non-significant. Yield is not accuracy.
- **Safety held**: no variant produced an identified pair with an invalid adjustment set. One null pair was claimed causal in seed 43 at capped sizes (interval excluded zero); it did not occur at full size.
- **Lagged variables did not help.** They nearly doubled the edge count and the identified pairs by one, with no added true-causal identifications. They also lack temporal-order background knowledge (a lag-1 node cannot be caused by a time-t node), which Twinie does not encode yet, so this track is unfinished rather than refuted.
- **Regime straddling made no difference here.** The simulated shift changes the coolant coefficient and not the graph, so this cannot show the harm of mixing regimes; a graph-changing shift is needed.
- **Block-aware stability is uninformative at these settings.** Uniform-row and contiguous-block resampling (50-row blocks, 5 runs of 1500 rows) both gave a skeleton Jaccard of 1.0 with 27 adjacencies in every run. A saturated skeleton is stable because nothing is ever removed, which says nothing about correctness. The comparison needs a configuration whose skeleton is not saturated, for example full-size windows.

## Limits

Synthetic data from one simulator and three seeds; no real equipment; no confidence intervals on these counts; lagged variables lack temporal-order constraints; stability comparison is degenerate as above. Nothing here justifies changing a threshold or gate, and none was changed.
