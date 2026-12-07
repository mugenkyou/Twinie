"""Edge direction semantics and orientation provenance (observational vs background knowledge)."""
from __future__ import annotations

import pytest

from twinie.engine.discovery.config import DiscoveryConfig
from twinie.engine.discovery.engine import CausalDiscoveryEngine, _edge_orientations
from twinie.engine.discovery.models import DiscoveredEdge, direction_status
from twinie.engine.simulator.simulator import FactorySimulator, SimulatorConfig, load_simulator_config
from pathlib import Path


def _e(a, ma, b, mb):
    return DiscoveredEdge(a, b, ma, mb, f"{a} {ma}{mb} {b}")


@pytest.mark.parametrize("marks,expected", [
    (("TAIL", "ARROW"), "directed"), (("CIRCLE", "ARROW"), "partially_directed"),
    (("TAIL", "CIRCLE"), "undirected"), (("CIRCLE", "CIRCLE"), "undirected"),
    (("ARROW", "ARROW"), "bidirected"), (("TAIL", "TAIL"), "undirected"),
])
def test_direction_status(marks, expected):
    assert direction_status(*marks) == expected


def test_orientation_source_without_background_knowledge():
    out = _edge_orientations((_e("A", "TAIL", "B", "ARROW"), _e("B", "CIRCLE", "C", "CIRCLE")), None)
    assert [o.orientation_source for o in out] == ["observational", "unresolved"]
    assert all(o.bk_influenced_ends == () for o in out)


def test_orientation_source_with_background_knowledge_diff():
    obs = (_e("S", "CIRCLE", "X", "CIRCLE"), _e("S", "CIRCLE", "Y", "ARROW"), _e("X", "CIRCLE", "Y", "CIRCLE"))
    now = (_e("S", "TAIL", "X", "ARROW"), _e("S", "TAIL", "Y", "ARROW"), _e("X", "CIRCLE", "Y", "CIRCLE"))
    out = {(o.source, o.target): o for o in _edge_orientations(now, obs)}
    assert out["S", "X"].orientation_source == "background_knowledge"
    assert out["S", "X"].bk_influenced_ends == ("source", "target")
    # The arrowhead into Y was already learned from the data; only the tail was supplied.
    assert out["S", "Y"].bk_influenced_ends == ("source",)
    assert out["X", "Y"].orientation_source == "unresolved"


@pytest.fixture(scope="module")
def reports():
    cfg = load_simulator_config(Path(__file__).resolve().parents[1] / "config" / "simulator.yaml")
    data = FactorySimulator(cfg, seed=7).run().iloc[:2000]
    mk = lambda tiers: CausalDiscoveryEngine(DiscoveryConfig(ci_test="fisherz_power", max_samples=2000,
                                                             enforce_setpoint_tiers=tiers)).discover(data)
    return mk(False), mk(True)


def test_background_knowledge_may_only_remove_edges_between_exogenous_variables(reports):
    # Found while auditing: forbidding arrowheads into both setpoints also deletes a spurious edge between
    # them, so the skeleton is not always preserved. The observational result keeps that edge visible.
    off, on = reports
    pairs = lambda es: {frozenset((e.source, e.target)) for e in es}
    assert off.observational_edges is None and on.observational_edges == off.edges
    removed = pairs(on.observational_edges) - pairs(on.edges)
    assert pairs(on.edges) <= pairs(on.observational_edges)
    assert all(p <= {"machine_load_setpoint", "coolant_setpoint"} for p in removed)


def test_no_setpoint_arrowhead_and_provenance_aligned(reports):
    off, on = reports
    setpoints = {"machine_load_setpoint", "coolant_setpoint"}
    for e in on.edges:
        assert not (e.target in setpoints and e.target_endpoint == "ARROW")
        assert not (e.source in setpoints and e.source_endpoint == "ARROW")
    assert [(o.source, o.target) for o in on.edge_orientations] == [(e.source, e.target) for e in on.edges]
    assert any(o.orientation_source == "background_knowledge" for o in on.edge_orientations)
    # Without background knowledge nothing may be labelled as supplied.
    assert all(o.orientation_source != "background_knowledge" for o in off.edge_orientations)
    assert on.to_dict()["edge_orientations"][0]["orientation_source"] in {"observational", "background_knowledge", "unresolved"}
