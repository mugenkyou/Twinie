"""Correlation trap and the graph-implied-null consistency gate.

Ground truth (twinie.engine.simulator.ground_truth): failure <- internal_stress <- {load, vibration, pressure}.
temperature is not an ancestor of failure, so do(temperature) has zero effect on failure; the two are
associated only through machine_load. With default discovery (FCI/KCI, 400 rows) near-copies of each
parent (pressure ~ load, coolant_flow ~ coolant_setpoint) separate temperature and failure from all
their causes, the PAG leaves them isolated, and GAC accepts the empty adjustment set. Before the gate,
g-computation then reported the confounded association (~+0.19) as a causal effect.
See docs/experiments/2026-12-02_correlation_trap_investigation.md.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from twinie.engine.discovery import CausalDiscoveryEngine, DiscoveryConfig
from twinie.engine.discovery.models import DiscoveredEdge, DiscoveryReport
from twinie.engine.scm import (
    CausalEffectEstimator,
    EffectEstimatorConfig,
    InterventionIdentifier,
    SCMBuilder,
)
from twinie.engine.simulator import FactorySimulator, GroundTruthSpec, load_simulator_config
from twinie.evaluation.identification_safety import is_ancestor, is_valid_adjustment_set

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "simulator.yaml"


def test_repo_and_packaged_simulator_configs_match() -> None:
    packaged = ROOT / "src" / "twinie" / "configs" / "simulator.yaml"
    assert CONFIG_PATH.read_bytes() == packaged.read_bytes()


# ------------------------------------------------------------------ the factory trap, end to end
@pytest.fixture(scope="module")
def trap() -> dict:
    config = load_simulator_config(CONFIG_PATH)
    pre = FactorySimulator(config, seed=42).run().iloc[: config.regime_shift_timestep]
    report = CausalDiscoveryEngine(DiscoveryConfig()).discover(pre, regime_label="pre_shift")
    scm = SCMBuilder().fit(pre, report)
    ident = InterventionIdentifier().identify(scm, report, "temperature", "failure", effect_type="total")
    kwargs = dict(target_value=float(pre["temperature"].mean() + pre["temperature"].std()),
                  baseline_value=None, single_regime_confirmed=True, temporal_continuity_confirmed=True)
    return {
        "pre": pre, "report": report, "ident": ident,
        "gated": CausalEffectEstimator().estimate(pre, ident, scm, **kwargs),
        "ungated": CausalEffectEstimator(EffectEstimatorConfig(test_implied_null=False)).estimate(pre, ident, scm, **kwargs),
    }


def test_trap_data_shows_the_spurious_association(trap: dict) -> None:
    pre = trap["pre"]
    assert pre["temperature"].corr(pre["failure"]) > 0.3


def test_trap_discovery_isolates_temperature_and_failure(trap: dict) -> None:
    # Documents the root cause; if discovery improves, update this test and the investigation doc.
    touched = {v for e in trap["report"].edges for v in (e.source, e.target)}
    assert "temperature" not in touched and "failure" not in touched


def test_trap_identification_flags_the_implied_null(trap: dict) -> None:
    ident = trap["ident"]
    assert ident.status == "IDENTIFIED"
    assert ident.adjustment_set == ()
    assert ident.implied_null_effect is True
    assert ident.to_dict()["implied_null_effect"] is True


def test_trap_gate_off_reproduces_the_false_causal_claim(trap: dict) -> None:
    est = trap["ungated"]
    assert est.status == "ESTIMATED"
    assert est.ci_lower is not None and est.ci_lower > 0.0  # CI excludes the true effect of 0


def test_trap_gated_estimator_abstains(trap: dict) -> None:
    est = trap["gated"]
    assert est.status == "UNSUPPORTED"
    assert est.estimated_effect is None and est.ci_lower is None and est.ci_upper is None
    assert "inconsistent with the data" in est.reasoning[0]
    assert est.diagnostics.get("implied_null_rejected") is True


def test_ground_truth_confirms_the_trap_is_a_trap() -> None:
    dag = {k: tuple(v) for k, v in GroundTruthSpec.from_config(load_simulator_config(CONFIG_PATH)).causal_graph.items()}
    assert not is_ancestor(dag, "temperature", "failure")
    assert not is_valid_adjustment_set(dag, "temperature", "failure", set())   # confounded by machine_load
    assert is_valid_adjustment_set(dag, "temperature", "failure", {"machine_load"})
    assert is_valid_adjustment_set(dag, "machine_load_setpoint", "failure", set())  # exogenous root
    assert not is_valid_adjustment_set(dag, "machine_load_setpoint", "failure", {"vibration"})  # mediator


# ------------------------------------------------------------------ the gate on small known graphs
def _report(df: pd.DataFrame, edges: tuple[DiscoveredEdge, ...]) -> DiscoveryReport:
    return DiscoveryReport(
        status="SUCCESS", algorithm="fci", ci_test="kci", alpha=0.05, n_rows_input=len(df),
        n_rows_used=len(df), variables=tuple(df.columns), edges=edges, sampling_strategy="uniform_random",
        subsampled=False, regime_label="test", enforce_setpoint_tiers=False, assumptions=("test",),
        limitations=("test",),
    )


def _data(effect: float, confounding: float, n: int = 600, seed: int = 3) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    v = rng.normal(size=n)  # cause of X only: makes a definite X --> Y edge visible in the PAG
    c = rng.normal(size=n)
    x = 0.5 * v + confounding * c + rng.normal(size=n)
    y = effect * x + confounding * c + rng.normal(scale=0.5, size=n)
    return pd.DataFrame({"V": v, "C": c, "X": x, "Y": y}, index=pd.Index(np.arange(n, dtype=np.int64), name="t"))


def _estimate(df: pd.DataFrame, edges: tuple[DiscoveredEdge, ...], **config) -> tuple:
    report = _report(df, edges)
    scm = SCMBuilder().fit(df, report)
    ident = InterventionIdentifier().identify(scm, report, "X", "Y")
    est = CausalEffectEstimator(EffectEstimatorConfig(n_bootstrap=100, **config)).estimate(
        df, ident, scm, target_value=0.5, baseline_value=0.0,
        single_regime_confirmed=True, temporal_continuity_confirmed=True)
    return ident, est


def test_gate_abstains_when_graph_wrongly_claims_no_effect() -> None:
    # Truth: X <- C -> Y and X -> Y. Graph (wrongly) has no edges: claims X has no effect on Y.
    ident, est = _estimate(_data(effect=1.0, confounding=1.0), edges=())
    assert ident.status == "IDENTIFIED" and ident.implied_null_effect
    assert est.status == "UNSUPPORTED" and est.estimated_effect is None


def test_gate_keeps_null_estimates_the_data_agree_with() -> None:
    # Truth: X and Y independent; graph has no edges, so the implied zero effect is correct. The gate is a
    # 95%-interval test, so it should wrongly abstain in about 1 in 20 datasets, not more.
    kept = 0
    for seed in range(20):
        ident, est = _estimate(_data(effect=0.0, confounding=0.0, seed=seed), edges=())
        assert ident.implied_null_effect
        if est.status == "ESTIMATED":
            assert est.ci_lower <= 0.0 <= est.ci_upper
            assert est.diagnostics["implied_null_rejected"] is False
            assert any("not evidence that the effect is exactly zero" in s for s in est.limitations)
            kept += 1
    assert kept >= 16, f"gate abstained on {20 - kept}/20 correct null graphs"


def test_gate_does_not_touch_a_genuinely_identified_effect() -> None:
    # Truth and graph agree: V --> X, C --> X, C --> Y, X --> Y. Effect 1.0 per unit; contrast 0.5 -> 0.5.
    edges = (DiscoveredEdge("V", "X", "TAIL", "ARROW", "V --> X"),
             DiscoveredEdge("C", "X", "TAIL", "ARROW", "C --> X"),
             DiscoveredEdge("C", "Y", "TAIL", "ARROW", "C --> Y"),
             DiscoveredEdge("X", "Y", "TAIL", "ARROW", "X --> Y"))
    ident, est = _estimate(_data(effect=1.0, confounding=1.0), edges=edges)
    assert ident.status == "IDENTIFIED" and not ident.implied_null_effect
    assert "C" in ident.adjustment_set
    assert est.status == "ESTIMATED"
    assert est.ci_lower <= 0.5 <= est.ci_upper


def test_gate_abstains_when_the_implication_cannot_be_tested() -> None:
    df = _data(effect=0.0, confounding=0.0)
    report = _report(df, ())
    scm = SCMBuilder().fit(df, report)
    ident = InterventionIdentifier().identify(scm, report, "X", "Y")
    est = CausalEffectEstimator(EffectEstimatorConfig(n_bootstrap=0)).estimate(
        df, ident, scm, target_value=0.5, baseline_value=0.0,
        single_regime_confirmed=True, temporal_continuity_confirmed=True)
    assert est.status == "UNSUPPORTED"
    assert "no bootstrap interval" in est.reasoning[0]


def test_gate_can_be_disabled_for_evaluation() -> None:
    _, est = _estimate(_data(effect=1.0, confounding=1.0), edges=(), test_implied_null=False)
    assert est.status == "ESTIMATED"
    with pytest.raises(ValueError):
        EffectEstimatorConfig(test_implied_null="yes")  # type: ignore[arg-type]
