from pathlib import Path

import pytest

from twinie.engine.discovery import DiscoveryConfig
from twinie.engine.simulator import FactorySimulator, load_simulator_config
from twinie.evaluation.discovery_stability import regime_stability, window_stability

CFG = DiscoveryConfig(algorithm="pc", ci_test="fisherz", max_samples=300)
SIM = load_simulator_config(Path(__file__).resolve().parents[1] / "config" / "simulator.yaml")
DATA = FactorySimulator(SIM, seed=42).run(n_samples=1200)


def test_window_stability_structure_and_note():
    out = window_stability(DATA, CFG, seeds=(1, 2, 3))
    assert out["n_runs"] == 3 and 0 <= out["skeleton_mean_pairwise_jaccard"] <= 1
    assert out["edges"] and "not causal probabilities" in out["note"]
    for e in out["edges"]:
        assert 0 < e["adjacency_frequency"] <= 1
        if e["adjacency_frequency"] < 1:
            assert any("only" in w for w in e["warnings"])
        if e["definitely_directed_runs"] == 0:
            assert e["orientation_agreement"] is None


def test_deterministic_for_same_seeds():
    assert window_stability(DATA, CFG, seeds=(1, 2)) == window_stability(DATA, CFG, seeds=(1, 2))


def test_needs_two_seeds_and_valid_boundary():
    with pytest.raises(ValueError):
        window_stability(DATA, CFG, seeds=(1,))
    with pytest.raises(ValueError):
        regime_stability(DATA, 0, CFG)


def test_regime_windows_reported_separately():
    out = regime_stability(DATA, 600, CFG, seeds=(1, 2))
    assert out["pre"]["n_runs"] == out["post"]["n_runs"] == 2
