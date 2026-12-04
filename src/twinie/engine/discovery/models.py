"""Immutable report and PAG edge models for Twinie causal discovery."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from twinie.engine.discovery.windows import RowWindowBoundaryEvidence

EndpointMark = Literal["TAIL", "ARROW", "CIRCLE"]
DiscoveryStatus = Literal["SUCCESS", "INSUFFICIENT_DATA"]

_EDGE_NOTATION: dict[tuple[EndpointMark, EndpointMark], str] = {
    ("TAIL", "ARROW"): "-->",
    ("CIRCLE", "ARROW"): "o->",
    ("CIRCLE", "CIRCLE"): "o-o",
    ("ARROW", "ARROW"): "<->",
    ("TAIL", "CIRCLE"): "--o",
    ("TAIL", "TAIL"): "---",
}


def format_edge_notation(
    source: str,
    target: str,
    source_endpoint: EndpointMark,
    target_endpoint: EndpointMark,
) -> str:
    """Format a PAG/CPDAG edge into a human-readable string."""
    connector = _EDGE_NOTATION.get((source_endpoint, target_endpoint))
    if connector is None:
        connector = f"{source_endpoint}--{target_endpoint}"
    return f"{source} {connector} {target}"


@dataclass(frozen=True)
class DiscoveredEdge:
    """Discovered graph edge preserving both endpoint marks explicitly."""

    source: str
    target: str
    source_endpoint: EndpointMark
    target_endpoint: EndpointMark
    notation: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize the edge to a JSON-safe dictionary."""
        return asdict(self)


@dataclass(frozen=True)
class DiscoveryReport:
    """Structured output report produced by CausalDiscoveryEngine.discover()."""

    status: DiscoveryStatus
    algorithm: str
    ci_test: str
    alpha: float
    n_rows_input: int
    n_rows_used: int
    variables: tuple[str, ...]
    edges: tuple[DiscoveredEdge, ...]
    sampling_strategy: str
    subsampled: bool
    regime_label: str | None
    enforce_setpoint_tiers: bool
    assumptions: tuple[str, ...]
    limitations: tuple[str, ...]
    reason: str | None = None
    # Power-aware Fisher-Z settings; None for other CI tests. They shape the graph, so they are part of
    # the model identity (causal_model/builder.py).
    min_detectable_effect: float | None = None
    effective_sample_size: bool | None = None
    # Provenance only, never part of the model identity: it does not shape the graph. Unavailable unless the
    # caller supplied known boundary positions.
    boundary_evidence: RowWindowBoundaryEvidence = field(default_factory=RowWindowBoundaryEvidence)
    # Non-factory datasets only: the variables declared exogenous. Empty for the factory, whose setpoints are fixed.
    exogenous_variables: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialize the discovery report to a strictly JSON-safe dictionary."""
        extra = {"exogenous_variables": list(self.exogenous_variables)} if self.exogenous_variables else {}
        return {
            **extra,
            "status": self.status,
            "algorithm": self.algorithm,
            "ci_test": self.ci_test,
            "alpha": self.alpha,
            "n_rows_input": self.n_rows_input,
            "n_rows_used": self.n_rows_used,
            "variables": list(self.variables),
            "edges": [edge.to_dict() for edge in self.edges],
            "sampling_strategy": self.sampling_strategy,
            "subsampled": self.subsampled,
            "regime_label": self.regime_label,
            "enforce_setpoint_tiers": self.enforce_setpoint_tiers,
            "assumptions": list(self.assumptions),
            "limitations": list(self.limitations),
            "reason": self.reason,
            "min_detectable_effect": self.min_detectable_effect,
            "effective_sample_size": self.effective_sample_size,
            "boundary_evidence": self.boundary_evidence.to_dict(),
        }
