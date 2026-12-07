---
description: How Twinie generates competing explanations from engine output, and why abstention is a result.
---
# Hypotheses and abstention

> The hypothesis generator (`src/twinie/engine/hypotheses.py`) and the `generate_hypotheses` MCP tool were present in the working tree but **not committed** when this page was written. Check `git log` before relying on them in a release.

## What it does

`generate_hypotheses(report, regime, outcome, identification, estimate)` is a pure function of structured engine outputs. It reads no raw data and no ground truth. Each rule states what it checked and returns a hypothesis with:

| Field | Meaning |
|---|---|
| `status` | `supported`, `contradicted`, `inconclusive` or `requires_further_investigation` |
| `supporting_evidence` | Observations present in the engine output |
| `contradicting_evidence` | Observations that argue against it |
| `missing_evidence` | What was not run (for example, no incident-window comparison) |
| `related_edges`, `variables` | Where in the graph it applies |
| `suggested_next_investigation` | The next check |
| `confidence` | Always `None`: the module documents that no defensible scoring method exists |

"Supported" means the named observations are present in the output. It does not mean the mechanism is proven.

## The four rules

| Id | Candidate explanation | Looks at |
|---|---|---|
| `heat_exchanger` | Declining heat-exchanger effectiveness | A graph link between coolant_flow and the outcome, plus a changed coolant-to-outcome correlation between windows |
| `hidden_stress` | Unmeasured mechanical stress | Bidirected edges (latent common cause) and links to `failure` |
| `machine_load` | Increased machine load | A shift in `machine_load` between windows and a graph link to the outcome |
| `coolant_blockage` | Possible coolant blockage | `coolant_flow` shifting while `coolant_setpoint` does not |

These map onto the [problem statement](problem-and-motivation.md): reduced cooling, increased load, and an unmeasured variable. They are **candidates to examine**, not conclusions.

## Abstention is a feature

Twinie declines to answer when the engine cannot justify one. The recorded reasons from `results/effect_evaluation.json` (FCI with KCI, seed 42) include:

- *Non-amenable causal path machine_load_setpoint -> machine_load -> pressure -> temperature: first edge … is not definite directed.* (identification abstention)
- *Conditional-support extrapolation fraction exceeded threshold 0.25.* (estimator abstention)
- *Target (38.0) or baseline … is outside observed treatment range [10.05, 35.00].* (estimator abstention)

In that evaluation, 8 requested contrasts produced 1 estimate, 1 identification abstention and 6 estimator abstentions. Reporting "no answer, because X" is the intended outcome when X holds. An analyst can then act on X: collect data in the missing range, add a confirmed assumption, or choose a different method.

## Role of language models

Hypotheses and estimates come from deterministic engine code. The optional Copilot (`apps/api/twinie_api/copilot.py`, Gemini, server-side key) discusses saved results; it does not prove causal claims. An MCP-connected agent likewise calls the same tools and must report assumptions and abstentions as returned.
