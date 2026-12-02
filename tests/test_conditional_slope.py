import numpy as np
import pandas as pd
import pytest

from twinie.engine.diagnostics.conditional_slope import ConditionalSlopeConfig, conditional_slope


def _window(rng, n, slope, coolant_follows_load=False):
    load = rng.uniform(0.2, 1.0, n)
    coolant = 10 + 25 * load + rng.normal(0, 1, n) if coolant_follows_load else rng.uniform(10, 35, n)
    temp = 45 + 65 * load + slope * coolant + rng.normal(0, 0.75, n)
    return pd.DataFrame({"machine_load": load, "coolant_flow": coolant, "temperature": temp})


CFG = ConditionalSlopeConfig("coolant_flow", "temperature", ("machine_load",), n_bootstrap=200, seed=1)


def test_detects_known_slope_change_and_covers_truth():
    rng = np.random.default_rng(0)
    r = conditional_slope([("a", _window(rng, 1000, -0.85)), ("b", _window(rng, 1000, -0.45))], CFG)
    c = r["comparisons"][0]
    assert r["status"] == "OK" and c["verdict"] == "slope_differs"
    assert c["ci"][0] <= 0.40 <= c["ci"][1]
    assert "not proof" in r["interpretation"]


def test_conditioning_avoids_false_alarm_from_changed_operating_mix():
    rng = np.random.default_rng(1)
    windows = [("a", _window(rng, 1000, -0.85)), ("b", _window(rng, 1000, -0.85, coolant_follows_load=True))]
    assert conditional_slope(windows, CFG)["comparisons"][0]["verdict"] == "no_detectable_difference"
    marginal = conditional_slope(windows, ConditionalSlopeConfig("coolant_flow", "temperature", n_bootstrap=200))
    assert marginal["comparisons"][0]["verdict"] == "slope_differs"  # the baseline is fooled


def test_small_window_is_insufficient_and_not_compared():
    rng = np.random.default_rng(2)
    r = conditional_slope([("a", _window(rng, 1000, -0.85)), ("b", _window(rng, 50, -0.45))], CFG)
    assert r["status"] == "INSUFFICIENT_DATA"
    assert r["comparisons"][0]["verdict"] == "inconclusive" and r["comparisons"][0]["ci"] is None


def test_treatment_almost_determined_by_controls_is_unstable():
    rng = np.random.default_rng(3)
    df = _window(rng, 1000, -0.85)
    df["coolant_flow"] = 10 + 25 * df["machine_load"] + rng.normal(0, 0.01, 1000)
    r = conditional_slope([("a", df)], CFG)
    assert r["windows"][0]["status"] == "UNSTABLE" and r["status"] == "UNSTABLE"


def test_different_treatment_ranges_warn():
    rng = np.random.default_rng(4)
    a, b = _window(rng, 800, -0.85), _window(rng, 800, -0.85)
    b["coolant_flow"] += 40
    warnings = conditional_slope([("a", a), ("b", b)], CFG)["comparisons"][0]["warnings"]
    assert any("ranges" in w for w in warnings)


def test_rejects_bad_configuration_and_missing_columns():
    with pytest.raises(ValueError):
        ConditionalSlopeConfig("x", "x")
    with pytest.raises(ValueError):
        conditional_slope([("a", pd.DataFrame({"coolant_flow": [1.0]}))], CFG)
