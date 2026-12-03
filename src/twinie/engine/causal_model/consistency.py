"""Does a PartialSCM still describe the discovery report it was built from?

An SCM stores the PAG as per-variable ancestral specs. `scm_edges` projects those back to edges so the
registry can compare them with the report's own edges and refuse an SCM whose graph has drifted.
"""
from __future__ import annotations

from collections.abc import Iterable

from twinie.engine.causal_model.builder import canonical_edges
from twinie.engine.causal_model.models import PartialSCM

# AncestralSpec field -> (mark at the neighbour, mark at the variable that owns the spec)
_MARKS = {
    "definite_ancestors": ("TAIL", "ARROW"),
    "possible_ancestors_or_confounded": ("CIRCLE", "ARROW"),
    "confirmed_confounded_with": ("ARROW", "ARROW"),
    "ambiguous_neighbors": ("CIRCLE", "CIRCLE"),
    "undirected_neighbors": ("TAIL", "TAIL"),
}


def scm_edges(scm: PartialSCM) -> list[list[str]]:
    """The SCM's graph as sorted [a, mark_at_a, b, mark_at_b] with a < b (same shape as canonical_edges)."""
    edges: set[tuple[str, str, str, str]] = set()
    for target, model in scm.variable_models.items():
        for field, (neighbour_mark, target_mark) in _MARKS.items():
            for neighbour in getattr(model.ancestral_spec, field):
                a, ma, b, mb = neighbour, neighbour_mark, target, target_mark
                if b < a:
                    a, ma, b, mb = b, mb, a, ma
                edges.add((a, ma, b, mb))
    return sorted(list(e) for e in edges)


def require_matching_edges(report_edges: Iterable, scm: PartialSCM) -> None:
    """Raise ValueError unless the SCM's graph is exactly the report's graph, endpoint marks included."""
    if canonical_edges(report_edges) != scm_edges(scm):
        raise ValueError("PartialSCM graph edges/endpoints do not match the discovery report's edges.")
