"""Offline evaluation against the simulator's ground truth. Never imported by the service or the MCP server."""

from __future__ import annotations

from twinie.evaluation.discovery.benchmark import (
    LatentProjectedGraph,
    compute_pairwise_jaccard_stability,
    derive_latent_projected_edges,
    run_benchmark,
    run_regime_evaluation,
    score_discovery_report,
    verify_scm_ambiguity_preservation,
)
from twinie.evaluation.estimation.effect_evaluation import (
    DEFAULT_INTERVENTION_SPECS,
    InterventionEvalSpec,
    evaluate_single_intervention,
    run_effect_evaluation,
    run_gate_isolation_evaluation,
    write_effect_evaluation_json,
)

__all__ = [
    "DEFAULT_INTERVENTION_SPECS",
    "InterventionEvalSpec",
    "LatentProjectedGraph",
    "compute_pairwise_jaccard_stability",
    "derive_latent_projected_edges",
    "evaluate_single_intervention",
    "run_benchmark",
    "run_effect_evaluation",
    "run_gate_isolation_evaluation",
    "run_regime_evaluation",
    "score_discovery_report",
    "verify_scm_ambiguity_preservation",
    "write_effect_evaluation_json",
]
