---
description: FCI, partial ancestral graphs, endpoint marks, conditional independence tests and edge provenance in Twinie.
---
# Causal discovery

Twinie uses the `causal-learn` implementation of **Fast Causal Inference (FCI)** by default (`engine/discovery/engine.py`; `VALID_ALGORITHMS` are `fci` and `pc`). FCI does not assume that every common cause is measured, so it returns a **partial ancestral graph (PAG)** rather than a DAG.

## Four different questions

| Stage | Question | Where in Twinie |
|---|---|---|
| Adjacency discovery | Are these two variables connected, given the others? | `engine/discovery/` |
| Orientation | Which edge directions does the evidence support? | `engine/discovery/`, background knowledge |
| Causal identification | Can the requested effect be estimated from this graph under stated assumptions? | `engine/identification/` |
| Effect estimation | What is the number, once identified? | `engine/estimation/` |

They are separate. A graph can be dense and still support no identified effect, and an effect can be identified from a graph whose other edges are unresolved.

## Reading a PAG

Each end of an edge has a mark: `TAIL`, `ARROW` or `CIRCLE` (`EndpointMark`). Twinie derives a `direction_status` from the pair of marks: `directed`, `partially_directed`, `undirected` or `bidirected`.

| Notation | Meaning |
|---|---|
| `A --> B` | A is an ancestor of B (definite direction) |
| `A o-> B` | B is not an ancestor of A; whether A causes B or a hidden common cause exists is unresolved |
| `A o-o B` | Direction unresolved at both ends |
| `A <-> B` | A hidden common cause is implied |

A circle is **not a guess to be filled in**. It means the data and assumptions do not settle the endpoint. Twinie keeps these visible and its identifier abstains when a needed path is not definite (for example *"first edge … is not definite directed"* appears as an abstention reason in `results/effect_evaluation.json`).

## Conditional independence tests

| `ci_test` | Description | Cost |
|---|---|---|
| `kci` | Kernel conditional independence; non-linear. Default, with a 400-row sample budget | Slow; seconds per graph at 400 rows, about two minutes at 1000 rows in one reported run |
| `fisherz` | Linear partial correlation (Fisher-Z) | Fast |
| `fisherz_power` | Fisher-Z that accepts "independent" only when a standardised partial coefficient of size `min_detectable_effect` (default 0.05) could have been detected at 80% power; otherwise the edge is **kept** | Fast |

The power gate is why this variant returns more edges: *no test was powered to remove them* is not evidence of an edge. The UI labels it "power-aware Fisher-Z". The benchmark section shows its effect ([Benchmark results](benchmarks.md)).

## Why a dense graph is not more knowledge

At 400 to 2,000 rows the power-aware variant returned all 28 possible adjacencies among 8 variables in the sweep ([Figure C](benchmarks.md#c-sample-size-sensitivity)). That graph recovers every true link by construction and conveys nothing. Recall alone is not a result; precision and the number of extra links matter.

## Background knowledge

Twinie supports **setpoint tiers** (`enforce_setpoint_tiers`): when the user confirms that `machine_load_setpoint` and `coolant_setpoint` have no causes in the measured set, edges *into* them are forbidden. This is an assumption supplied by a person, not something the data established. It works only for those two column names.

Every edge records its provenance in `orientation_source`:

| Value | Meaning |
|---|---|
| `observational` | The same marks come out without background knowledge |
| `background_knowledge` | The marks were set by the supplied assumption |
| `unresolved` | At least one endpoint remains a circle |

The report keeps the no-background-knowledge result as `observational_edges` so the difference is auditable. In the Fisher-Z sweep, the share of correctly oriented edges was 0 without background knowledge and about 0.22 with it ([Figure E](benchmarks.md#e-orientation-accuracy)), and the seven definite arrows in the 5,000-row graph all leave a setpoint, so their direction comes from the assumption.

## Limits

- Discovery assumes one homogeneous regime per window; it does not split regimes.
- Finite-sample tests make Type I and Type II errors.
- Discovered edges are ancestral relationships under assumptions, not verified physical mechanisms.
- Binary `failure` is treated as 0/1 by the linear tests (a linear-probability approximation).
