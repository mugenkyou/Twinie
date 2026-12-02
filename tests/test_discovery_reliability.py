"""Phase 2: power-aware discovery, exogenous-setpoint visibility, block-length selection, evaluation oracles.

See docs/experiments/2026-12-02_phase2_discovery_reliability.md.
"""
from __future__ import annotations

import contextlib
import io
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from twinie.engine.discovery import CausalDiscoveryEngine, DiscoveryConfig
from twinie.engine.discovery.ci_tests import PowerAwareFisherZ, bartlett_effective_n
from twinie.engine.discovery.models import DiscoveredEdge, DiscoveryReport
from twinie.engine.estimation.block_length import politis_white_block_length
from twinie.engine.scm import CausalEffectEstimator, EffectEstimatorConfig, InterventionIdentifier, SCMBuilder
from twinie.engine.simulator import FactorySimulator, load_simulator_config

ROOT = Path(__file__).resolve().parents[1]
CFG = load_simulator_config(ROOT / "config" / "simulator.yaml")


def _ar1(rng, n, phi):
    v = np.zeros(n)
    e = rng.normal(size=n)
    for t in range(1, n):
        v[t] = phi * v[t - 1] + e[t]
    return v


# ------------------------------------------------------------------ power-aware CI test
def _proxy_data(n=3000, seed=0):
    # W is a near-copy of X; Y depends on X (coefficient 1) and on a strong other cause C.
    rng = np.random.default_rng(seed)
    x = rng.normal(size=n)
    w = x + 0.02 * rng.normal(size=n)
    c = rng.normal(size=n)
    y = x + 10 * c + rng.normal(size=n)
    return np.column_stack([x, w, c, y])


def test_power_guard_refuses_to_call_an_underpowered_test_independent() -> None:
    data = _proxy_data()
    plain = PowerAwareFisherZ(data, min_detectable_effect=1e9, effective_sample_size=False)
    guarded = PowerAwareFisherZ(data, min_detectable_effect=0.1, effective_sample_size=False)
    # X _||_ Y | W: false, but W absorbs almost all of X and C swamps Y, so plain Fisher-Z cannot see it.
    assert plain(0, 3, [1]) > 0.05
    assert guarded(0, 3, [1]) == 0.0 and guarded.underpowered == 1
    # With C also conditioned on the test is powered and finds the dependence.
    assert guarded(0, 3, [1, 2]) < 0.05


def test_power_guard_still_accepts_well_powered_independence() -> None:
    rng = np.random.default_rng(1)
    data = rng.normal(size=(3000, 3))
    t = PowerAwareFisherZ(data, min_detectable_effect=0.1)
    assert t(0, 1, []) > 0.01 and t(0, 1, [2]) > 0.01
    assert t.underpowered == 0


def test_bartlett_effective_sample_size() -> None:
    rng = np.random.default_rng(2)
    n = 4000
    assert bartlett_effective_n(rng.normal(size=n), rng.normal(size=n), 200) > 0.8 * n
    assert bartlett_effective_n(_ar1(rng, n, 0.95), _ar1(rng, n, 0.95), 500) < 0.2 * n


def test_discovery_config_validates_new_fields() -> None:
    DiscoveryConfig(ci_test="fisherz_power", min_detectable_effect=0.2, effective_sample_size=False)
    with pytest.raises(ValueError):
        DiscoveryConfig(ci_test="fisherz_power", min_detectable_effect=0.0)
    with pytest.raises(ValueError):
        DiscoveryConfig(ci_test="fisherz_power", effective_sample_size="yes")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        DiscoveryConfig(algorithm="pc", ci_test="fisherz_power")
    assert DiscoveryConfig().ci_test == "kci"  # default unchanged


@pytest.fixture(scope="module")
def factory_pre() -> pd.DataFrame:
    return FactorySimulator(CFG, seed=42).run().iloc[: CFG.regime_shift_timestep]


def test_power_aware_discovery_connects_temperature_to_both_causes(factory_pre: pd.DataFrame) -> None:
    # The correlation trap's root cause: default KCI isolates temperature (see test_correlation_trap.py).
    cfg = DiscoveryConfig(ci_test="fisherz_power", max_samples=len(factory_pre), enforce_setpoint_tiers=True)
    with contextlib.redirect_stdout(io.StringIO()):
        report = CausalDiscoveryEngine(cfg).discover(factory_pre, regime_label="pre_shift")
    adj = {frozenset((e.source, e.target)) for e in report.edges}
    assert frozenset(("machine_load", "temperature")) in adj
    assert frozenset(("coolant_flow", "temperature")) in adj
    assert frozenset(("machine_load_setpoint", "coolant_setpoint")) not in adj
    assert any("Power-aware Fisher-Z" in a for a in report.assumptions)


@pytest.fixture(scope="module")
def recommended(factory_pre: pd.DataFrame):
    cfg = DiscoveryConfig(ci_test="fisherz_power", max_samples=len(factory_pre), enforce_setpoint_tiers=True)
    with contextlib.redirect_stdout(io.StringIO()):
        report = CausalDiscoveryEngine(cfg).discover(factory_pre, regime_label="pre_shift")
    return report, SCMBuilder().fit(factory_pre, report)


def test_recommended_config_does_not_identify_the_correlation_trap(factory_pre, recommended) -> None:
    report, scm = recommended
    ident = InterventionIdentifier().identify(scm, report, "temperature", "failure")
    assert ident.status != "IDENTIFIED"


def test_recommended_config_recovers_a_real_setpoint_effect(factory_pre, recommended) -> None:
    from twinie.evaluation.structural_oracle import structural_do_contrast
    report, scm = recommended
    ident = InterventionIdentifier().identify(scm, report, "coolant_setpoint", "temperature")
    assert ident.status == "IDENTIFIED" and not ident.implied_null_effect
    est = CausalEffectEstimator().estimate(factory_pre, ident, scm, target_value=26.1, baseline_value=22.5,
                                           single_regime_confirmed=True, temporal_continuity_confirmed=True)
    truth = structural_do_contrast(CFG, "pre_shift", "coolant_setpoint", 26.1, 22.5)["temperature"]
    assert est.status == "ESTIMATED" and est.ci_lower <= truth <= est.ci_upper


# ------------------------------------------------------------------ exogenous setpoints are visible
def _chain_report(df: pd.DataFrame, tiers: bool) -> DiscoveryReport:
    edges = (DiscoveredEdge("machine_load_setpoint", "machine_load", "TAIL", "ARROW", "machine_load_setpoint --> machine_load"),
             DiscoveredEdge("machine_load", "temperature", "TAIL", "ARROW", "machine_load --> temperature"))
    return DiscoveryReport(status="SUCCESS", algorithm="fci", ci_test="kci", alpha=0.05, n_rows_input=len(df),
                           n_rows_used=len(df), variables=tuple(df.columns), edges=edges,
                           sampling_strategy="uniform_random", subsampled=False, regime_label="t",
                           enforce_setpoint_tiers=tiers, assumptions=("t",), limitations=("t",))


def test_declared_exogenous_setpoint_makes_its_effect_identifiable() -> None:
    rng = np.random.default_rng(3)
    ls = rng.normal(0.6, 0.2, 800)
    load = ls + rng.normal(0, 0.05, 800)
    df = pd.DataFrame({"machine_load_setpoint": ls, "machine_load": load,
                       "temperature": 50 + 60 * load + rng.normal(0, 1, 800)},
                      index=pd.Index(np.arange(800, dtype=np.int64), name="t"))
    for tiers, expected in ((False, "UNSUPPORTED"), (True, "IDENTIFIED")):
        rep = _chain_report(df, tiers)
        ident = InterventionIdentifier().identify(SCMBuilder().fit(df, rep), rep, "machine_load_setpoint", "temperature")
        assert ident.status == expected
    assert not ident.implied_null_effect and ident.adjustment_set == ()
    assert any("declared exogenous" in a for a in ident.assumptions)
    est = CausalEffectEstimator(EffectEstimatorConfig(n_bootstrap=100)).estimate(
        df, ident, SCMBuilder().fit(df, rep), target_value=0.7, baseline_value=0.6,
        single_regime_confirmed=True, temporal_continuity_confirmed=True)
    assert est.status == "ESTIMATED" and est.ci_lower <= 6.0 <= est.ci_upper


# ------------------------------------------------------------------ block length
def test_politis_white_block_length_tracks_dependence() -> None:
    rng = np.random.default_rng(4)
    assert politis_white_block_length(rng.normal(size=5000)) < 5
    assert politis_white_block_length(_ar1(rng, 5000, 0.95)) > 30


def test_estimator_auto_block_rule_reports_its_length() -> None:
    rng = np.random.default_rng(5)
    n = 2000
    x = _ar1(rng, n, 0.95)
    df = pd.DataFrame({"X": x, "Y": 0.5 * x + _ar1(rng, n, 0.95)}, index=pd.Index(np.arange(n, dtype=np.int64), name="t"))
    rep = DiscoveryReport(status="SUCCESS", algorithm="fci", ci_test="kci", alpha=0.05, n_rows_input=n, n_rows_used=n,
                          variables=("X", "Y"), edges=(DiscoveredEdge("X", "Y", "TAIL", "ARROW", "X --> Y"),),
                          sampling_strategy="uniform_random", subsampled=False, regime_label="t",
                          enforce_setpoint_tiers=False, assumptions=("t",), limitations=("t",))
    scm = SCMBuilder().fit(df, rep)
    from dataclasses import replace
    ident = replace(InterventionIdentifier().identify(scm, rep, "X", "Y"), status="IDENTIFIED", adjustment_set=(),
                    rigour="FORMAL", implied_null_effect=False)
    kw = dict(target_value=1.0, baseline_value=0.0, single_regime_confirmed=True, temporal_continuity_confirmed=True)
    auto = CausalEffectEstimator(EffectEstimatorConfig(block_length_rule="auto")).estimate(df, ident, scm, **kw)
    fixed = CausalEffectEstimator(EffectEstimatorConfig()).estimate(df, ident, scm, **kw)
    assert auto.diagnostics["bootstrap_block_length"] > 20
    assert "bootstrap_block_length" not in fixed.diagnostics  # default output unchanged
    with pytest.raises(ValueError):
        EffectEstimatorConfig(block_length_rule="adaptive")  # type: ignore[arg-type]


# ------------------------------------------------------------------ evaluation-only oracles
def test_structural_oracle_matches_simulator_do() -> None:
    from twinie.evaluation.estimation.effect_evaluation import _compute_paired_oracle_contrast_df
    from twinie.evaluation.structural_oracle import structural_do_contrast
    for regime in ("pre_shift", "post_shift"):
        mc = structural_do_contrast(CFG, regime, "machine_load_setpoint", 0.7, 0.6)
        sim = _compute_paired_oracle_contrast_df(CFG, regime_label=regime, treatment="machine_load_setpoint",
                                                 target_value=0.7, baseline_value=0.6, n_samples=5000,
                                                 n_repeats=20, base_seed=5)
        assert abs(mc["temperature"] - sim["delta_temperature_mean"].mean()) < 0.01
        se = sim["delta_failure_rate"].std(ddof=1) / np.sqrt(len(sim))
        assert abs(mc["failure"] - sim["delta_failure_rate"].mean()) < 4 * se


def test_oracle_pag_identifies_nothing_without_background_knowledge(factory_pre: pd.DataFrame) -> None:
    from twinie.evaluation.discovery_reliability import identifiable_in_truth
    assert not any(identifiable_in_truth(CFG, factory_pre, tiers=False).values())
    with_tiers = identifiable_in_truth(CFG, factory_pre, tiers=True)
    assert with_tiers[("machine_load_setpoint", "temperature")] and with_tiers[("coolant_flow", "temperature")]
    assert not with_tiers[("temperature", "failure")]


def test_engine_never_imports_evaluation_oracles() -> None:
    for path in (ROOT / "src" / "twinie" / "engine").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "twinie.evaluation" not in text and "structural_oracle" not in text, path
