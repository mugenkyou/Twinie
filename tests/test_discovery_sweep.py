"""Metric definitions and determinism of the controlled sweep. No KCI, small fixtures."""
from __future__ import annotations

from pathlib import Path

import pytest

from twinie.engine.discovery.models import DiscoveredEdge
from twinie.engine.simulator.simulator import load_simulator_config
from twinie.evaluation.discovery.benchmark import LatentProjectedGraph
from twinie.evaluation.discovery.sweep import Cell, run_sweep, score_edges

TRUTH = LatentProjectedGraph(("A", "B", "C", "D"), (("A", "B"), ("B", "C")), (), {})


def e(a, ma, b, mb):
    return DiscoveredEdge(a, b, ma, mb, f"{a} {ma}{mb} {b}")


def test_metrics_on_a_hand_built_graph():
    # A-->B correct, C --> B reversed, A o-> D extra and unresolved; nothing else.
    s = score_edges([e("A", "TAIL", "B", "ARROW"), e("C", "TAIL", "B", "ARROW"), e("A", "CIRCLE", "D", "ARROW")], TRUTH)
    assert (s["tp"], s["fp"], s["fn"]) == (2, 1, 0)
    assert s["precision"] == pytest.approx(2 / 3) and s["recall"] == 1.0 and s["fdr"] == pytest.approx(1 / 3)
    assert s["orientation_correct"] == 1 and s["orientation_accuracy"] == 0.5  # denominator: recovered true adjacencies
    assert s["wrong_direction_edges"] == 1 and s["unresolved_edges"] == 1
    assert s["shd"] == 1 + 0 + 1  # one extra edge + one recovered adjacency not exactly the true arrow


def test_unresolved_edges_are_never_counted_as_correctly_oriented():
    s = score_edges([e("A", "CIRCLE", "B", "CIRCLE"), e("B", "CIRCLE", "C", "ARROW")], TRUTH)
    assert s["tp"] == 2 and s["orientation_correct"] == 0 and s["orientation_accuracy"] == 0.0 and s["unresolved_edges"] == 2


def test_background_knowledge_orientation_is_excluded_from_observational_accuracy():
    pairs = {frozenset("AB"): "background_knowledge", frozenset("BC"): "observational"}
    s = score_edges([e("A", "TAIL", "B", "ARROW"), e("B", "TAIL", "C", "ARROW")], TRUTH, pairs)
    assert s["orientation_correct"] == 2 and s["orientation_correct_excluding_bk"] == 1


def test_empty_graph_has_undefined_not_zero_precision():
    s = score_edges([], TRUTH)
    assert s["precision"] is None and s["recall"] == 0.0 and s["fdr"] is None and s["shd"] == 2


def test_sweep_is_deterministic_and_reports_both_background_knowledge_settings():
    base = load_simulator_config(Path(__file__).resolve().parents[1] / "config" / "simulator.yaml")
    cell = [Cell("fisherz_power", 600, 0)]
    strip = lambda rows: [{k: v for k, v in r.items() if k != "runtime_s"} for r in rows]
    a, b = run_sweep(base, cell), run_sweep(base, cell)
    assert strip(a) == strip(b)
    off, on = a
    assert (off["background_knowledge"], on["background_knowledge"]) == (False, True) and off["failure"] is None
    assert off["orientation_correct_excluding_bk"] <= off["orientation_correct"]
    assert on["orientation_correct_excluding_bk"] <= on["orientation_correct"]
