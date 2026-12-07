---
description: NeuroRoute, Twinie's rule-based, human-approved discovery-method routing.
---
# NeuroRoute

NeuroRoute is the name the dashboard and Copilot use for Twinie's **discovery-method routing**. It recommends a supported discovery configuration for the data at hand, explains why, lists what it rejected, and states the assumptions that need a person's confirmation.

## What it is, and is not

- **It is rule-based.** `src/twinie/intelligence/adaptive.py` (router id `adaptive_rules_v1`) ranks candidates by explicit ordered rules, not a probability or learned score. `routing.py` holds the older fixed router (`rule_based_v1`), kept as an evaluation baseline. The code comments say it adapts the routing pattern of the earlier NeuroRoute project (kept in the sibling `neuroroute-twinie-migration` folder).
- **It is advisory.** It never runs discovery, never overrides identification or abstention, and never enables setpoint exogeneity unless the caller confirmed it.
- **It reads only observable evidence**: column names, row count, data-quality status, and regime context. It does not read simulator ground truth.

## Decision procedure (from `adaptive.py`)

1. **Gates**: data quality, regime fit of the window, rows and failure events the engine needs. A gate can produce *no recommendation*.
2. **Eligibility**: every supported configuration is a candidate. Each is rejected with a reason if it needs an unconfirmed assumption, has a documented safety risk, cannot meet engine minimums on this data, or already returned `INSUFFICIENT_DATA` for this exact data and configuration.
3. **Ranking**, in order: documented evaluation evidence that applies to this dataset; fewer non-null false identifications in that evidence; more effects recovered; fewer assumptions; a fixed candidate order with the engine default first.

Without applicable evidence (real data, other columns, windows under 5,000 rows) only the last two rules apply, so the conservative engine default wins and the decision says it is *not sufficiently supported*.

Causal memory is context only: it never changes eligibility or ranking.

## The decision record

A `RouteDecision` contains `selected`, `rationale`, `rejected` (each with a reason), `assumptions`, `limitations`, `estimation_pathway`, `router`, `adaptive`, `evidence` and `inputs`. Decisions are stored and retrievable with `get_routing_decision`, `list_routing_decisions` (MCP) or `GET /api/routing/decisions`.

## Human approval

The recommendation is a proposal. `accept_routing_decision` (MCP), `POST /api/routing/decisions/{decision_id}/accept` (REST) records the acceptance and the acknowledged assumptions. Until then `run_investigation` stops with `needs_acceptance`. See [Investigation workflow](investigation-workflow.md).

![Routing inspector in the dashboard](public/images/03_routing_inspector.png)

## Evidence behind the rules, and its limits

The rules cite `docs/experiments/SCIENTIFIC_VALIDATION.md`, which covers one simulated causal structure (two parameterisations, 16 windows). The routing decision tests in `results/validation/routing_decisions.md` check that the router picks the expected configuration in constructed scenarios; that verifies the rules behave as written, not that the chosen method is accurate on real equipment. See [Benchmark limitations](benchmark-limitations.md).
