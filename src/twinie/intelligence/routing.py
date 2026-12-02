"""Rule-based analysis routing: choose a supported discovery configuration and explain the choice.

Adapts NeuroRoute's routing pattern (neuroroute/routing/router.py: Router.rank / RouteDecision with a
rationale and an `excluded` list carrying a reason per rejected candidate). Since Phase 5 the service uses
adaptive.decide instead; this fixed router stays as the evaluation baseline. It is NOT adaptive:
there is no learning, scoring from history or feedback. Every rule below cites the Phase 2 evidence
it rests on (docs/experiments/2026-12-02_phase2_discovery_reliability.md), which covers one simulated
causal structure only. The router is advisory: it never runs discovery, never overrides
identification or abstention, and never turns on setpoint exogeneity unless the caller confirmed it.

It reads only observable evidence (column names, row count, data-quality status). It does not import
the simulator ground truth or the evaluation harnesses.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from twinie.engine.discovery.config import SETPOINT_COLUMNS, DiscoveryConfig

EVIDENCE = "docs/experiments/2026-12-02_phase2_discovery_reliability.md"


@dataclass(frozen=True)
class RouteDecision:
    """A selected discovery configuration (or none) with its reasoning, rejections and assumptions."""

    selected: dict[str, Any] | None
    rationale: tuple[str, ...]
    rejected: tuple[dict[str, str], ...]
    assumptions: tuple[str, ...]
    limitations: tuple[str, ...]
    estimation_pathway: str | None
    router: str = "rule_based_v1"
    adaptive: bool = False
    evidence: str = EVIDENCE
    inputs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _config(**kwargs: Any) -> dict[str, Any]:
    return asdict(DiscoveryConfig(**kwargs))  # validates the combination before recommending it


_COMMON_LIMITATIONS = (
    "Rules are fixed and were derived on one simulated factory structure (two parameterisations, "
    "16 windows); they are not evidence of general reliability on real equipment.",
    "The router does not detect regimes: the caller must supply a single-regime observation window.",
    "Only one estimation pathway exists (outcome-regression g-computation with block bootstrap); "
    "it runs only after IDENTIFIED and may still abstain.",
)


def route_discovery(
    *,
    columns: list[str],
    n_rows: int,
    data_quality_status: str | None,
    setpoints_exogenous_confirmed: bool,
) -> RouteDecision:
    """Recommend a discovery configuration from observable evidence and explicit user assumptions."""
    inputs = {
        "columns": list(columns),
        "n_rows": int(n_rows),
        "data_quality_status": data_quality_status,
        "setpoints_exogenous_confirmed": bool(setpoints_exogenous_confirmed),
    }
    rejected: list[dict[str, str]] = []

    if data_quality_status is None:
        return RouteDecision(
            selected=None,
            rationale=("Data quality has not been assessed for this dataset; assess it before routing.",),
            rejected=(),
            assumptions=(),
            limitations=_COMMON_LIMITATIONS,
            estimation_pathway=None,
            inputs=inputs,
        )
    if data_quality_status == "FAIL":
        return RouteDecision(
            selected=None,
            rationale=(
                "Data quality FAILED. No discovery configuration is recommended: any graph learned "
                "from this window would rest on data the quality monitor rejected.",
            ),
            rejected=(),
            assumptions=(),
            limitations=_COMMON_LIMITATIONS,
            estimation_pathway=None,
            inputs=inputs,
        )

    has_setpoints = all(c in columns for c in SETPOINT_COLUMNS)
    rationale: list[str] = []
    if data_quality_status == "WARNING":
        rationale.append("Data quality has WARNINGS; review them before trusting any result.")

    pc = {"config": "pc / fisherz", "reason": "PC assumes causal sufficiency (no latent confounders); "
          "the factory has a latent cause (internal stress), so PC stays a comparison baseline only."}

    if setpoints_exogenous_confirmed and has_setpoints:
        selected = _config(ci_test="fisherz_power", max_samples=max(10, n_rows), enforce_setpoint_tiers=True)
        rationale += [
            "Setpoint exogeneity was explicitly confirmed and both setpoint columns are present.",
            "FCI with power-aware Fisher-Z (delta 0.05), all rows, setpoint tiers: Phase 2 recommended "
            "configuration. Skeleton recall 1.00; 70 of 120 identifiable effects recovered on held-out "
            "seeds with 0 false causal claims and 0 invalid adjustment sets.",
        ]
        rejected += [
            {"config": "fci / kci, 400 rows (engine default)",
             "reason": "Recall 0.41; recovered 0 non-zero effects in Phase 2."},
            {"config": "fci / kci + setpoint tiers",
             "reason": "Made 4 biased non-null identifications in scenario B (Phase 2 §4.4)."},
            {"config": "fci / fisherz_power, delta 0.20",
             "reason": "Adjusted for a descendant and made biased claims on held-out seed 47 (§4.4)."},
            pc,
        ]
        assumptions = (
            "Setpoints (machine_load_setpoint, coolant_setpoint) have NO observed or latent causes. "
            "This is user-confirmed background knowledge, not something the data established.",
            "Rows are in time order (the effective-sample-size correction uses autocorrelation).",
            "Approximately linear relationships (Fisher-Z partial correlation).",
        )
        limitations = _COMMON_LIMITATIONS + (
            "Skeleton precision falls to about 0.50: proxy-redundant edges are kept.",
            "Bootstrap intervals under-cover machine_load_setpoint effects (28 of 50 on held-out seeds).",
            "No non-setpoint treatment effect was recovered in Phase 2.",
        )
    else:
        selected = _config()
        if setpoints_exogenous_confirmed and not has_setpoints:
            rationale.append("Setpoint exogeneity was confirmed, but the dataset lacks setpoint columns, "
                             "so setpoint tiers cannot apply.")
        rationale += [
            "Without confirmed setpoint exogeneity, the conservative engine default is kept "
            "(FCI / KCI, 400 rows, no tiers).",
            "Phase 2: without background knowledge even a perfect PAG identifies no non-zero effect on "
            "this structure, so expect identification to abstain for most pairs.",
        ]
        rejected += [
            {"config": "fci / fisherz_power + setpoint tiers",
             "reason": "Requires the setpoint-exogeneity assumption, which was not confirmed."},
            {"config": "fci / kci + setpoint tiers",
             "reason": "Requires the setpoint-exogeneity assumption, which was not confirmed."},
            pc,
        ]
        assumptions = ("KCI is non-parametric; binary failure is encoded as 0/1.",)
        limitations = _COMMON_LIMITATIONS + ("KCI on 400 subsampled rows had skeleton recall 0.41 in Phase 2.",)

    return RouteDecision(
        selected=selected,
        rationale=tuple(rationale),
        rejected=tuple(rejected),
        assumptions=assumptions,
        limitations=limitations,
        estimation_pathway="g_computation_block_bootstrap (after IDENTIFIED only)",
        inputs=inputs,
    )


def known_estimate_caveats(*, treatment: str, enforce_setpoint_tiers: bool, ci_test: str) -> list[str]:
    """Evaluation-derived caveats that the estimator itself cannot see (Phase 2 §5)."""
    caveats = []
    if treatment == "machine_load_setpoint":
        caveats.append(
            "Known limitation: confidence intervals for machine_load_setpoint effects under-covered the "
            "simulator truth in Phase 2 (28 of 50 on held-out seeds). The linear outcome model is "
            "misspecified where load saturates at its operating limit. Treat the interval as too narrow."
        )
    if enforce_setpoint_tiers and ci_test != "fisherz_power":
        caveats.append(
            "Setpoint tiers combined with a CI test other than fisherz_power made biased identifications "
            "in Phase 2 (scenario B). Identification is only as safe as discovery."
        )
    return caveats
