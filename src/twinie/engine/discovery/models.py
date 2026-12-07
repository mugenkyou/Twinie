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


DirectionStatus = Literal["directed", "partially_directed", "undirected", "bidirected"]
OrientationSource = Literal["observational", "background_knowledge", "unresolved"]


def direction_status(source_endpoint: EndpointMark, target_endpoint: EndpointMark) -> DirectionStatus:
    """Direction semantics of a PAG edge from its two marks (see the legend in the web app)."""
    marks = {source_endpoint, target_endpoint}
    if (source_endpoint, target_endpoint) == ("TAIL", "ARROW"):
        return "directed"
    if (source_endpoint, target_endpoint) == ("ARROW", "ARROW"):
        return "bidirected"
    if "ARROW" in marks:
        return "partially_directed"  # an arrowhead is definite; the other end is not
    return "undirected"  # o-o, --o, ---: no arrowhead established


@dataclass(frozen=True)
class EdgeOrientation:
    """How one edge's marks were obtained. Separate from DiscoveredEdge so model identity is untouched.

    orientation_source: 'observational' (the same marks come out without background knowledge),
    'background_knowledge' (at least one mark differs from the run without it), or 'unresolved' (no arrowhead
    or tail was established by either). bk_influenced_ends lists which of source/target marks differ.
    Per-edge test statistics are not available: constraint search returns only the final graph.
    """

    source: str
    target: str
    direction_status: DirectionStatus
    orientation_source: OrientationSource
    bk_influenced_ends: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["bk_influenced_ends"] = list(self.bk_influenced_ends)
        return d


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
    # One entry per edge, aligned with `edges`. Provenance only, never part of the model identity.
    edge_orientations: tuple[EdgeOrientation, ...] = ()
    # Only with background knowledge on: the same search without it, preserved so the observational result
    # is never lost. None when no background knowledge was applied (then `edges` already is that result).
    observational_edges: tuple[DiscoveredEdge, ...] | None = None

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
            "edge_orientations": [o.to_dict() for o in self.edge_orientations],
            "observational_edges": None if self.observational_edges is None
            else [e.to_dict() for e in self.observational_edges],
        }
