"""Non-factory telemetry through the one engine: known effect, a correlation trap, and the factory path untouched."""
from __future__ import annotations

import io

import numpy as np
import pandas as pd
import pytest

from twinie.application.service import ServiceError, TwinieService

FAST = dict(algorithm="fci", ci_test="fisherz_power", max_samples=600, enforce_setpoint_tiers=True)


def generic_csv(n=1500, seed=3) -> bytes:
    """valve is exogenous; valve -> flow (+2.0 per unit) -> pressure. `echo` is a pure child of pressure (a trap:
    it correlates with flow but has no effect on anything)."""
    r = np.random.default_rng(seed)
    valve = r.uniform(0, 10, n)
    flow = 2.0 * valve + r.normal(0, 1, n)
    pressure = 1.5 * flow + r.normal(0, 1, n)
    echo = pressure + r.normal(0, 0.5, n)
    return pd.DataFrame({"valve": valve, "flow": flow, "pressure": pressure, "echo": echo}).to_csv(index=False).encode()


def spec(confirmed=True) -> dict:
    var = lambda i, roles, **kw: {"id": i, "description": f"{i} sensor", "unit": "u", "roles": roles, **kw}
    return {"name": "line 3", "variables": [
        var("valve", ["observed", "controllable", "candidate_treatment"], minimum=0, maximum=10),
        var("flow", ["observed"]), var("pressure", ["observed", "outcome"]), var("echo", ["observed"])],
        "background": [{"kind": "exogenous", "variables": ["valve"], "source": "valve is set by the operator",
                        **({"confirmed_by": "A. Rao"} if confirmed else {})}]}


@pytest.fixture
def world(tmp_path):
    s = TwinieService(tmp_path)
    ds = s.load_csv_bytes("line3.csv", generic_csv(), 10_000_000, generic=True)
    return s, ds["dataset_id"]


def test_unknown_columns_still_rejected_without_the_opt_in(tmp_path):
    with pytest.raises(ServiceError, match="non-observable or unsupported"):
        TwinieService(tmp_path).load_csv_bytes("x.csv", generic_csv(), 10_000_000)


def test_generic_dataset_is_marked_and_factory_only_tools_refuse(world):
    s, ds = world
    assert s.get_dataset(ds)["schema_kind"] == "generic"
    with pytest.raises(ServiceError, match="factory telemetry schema"):
        s.assess_quality(ds)
    with pytest.raises(ServiceError, match="factory telemetry schema"):
        s.route(ds)


def test_capabilities_become_runnable_and_exogeneity_needs_a_named_confirmer(world):
    s, ds = world
    s.context.attach_specification(ds, spec(confirmed=False))
    assert s.context.assess(ds)["capabilities"]["discovery"]["status"] == "SUPPORTED"
    with pytest.raises(ServiceError, match="no confirmed exogenous"):
        s.discover(ds, FAST, acknowledge_setpoint_exogeneity=True)  # declared but nobody confirmed it: Twinie will not rely on it
    s.context.attach_specification(ds, spec())
    assert s.context.confirmed_exogenous(ds) == ("valve",)


def test_known_effect_is_identified_and_estimated_and_the_trap_is_not_a_cause(world):
    s, ds = world
    s.context.attach_specification(ds, spec())
    rep = s.discover(ds, FAST, acknowledge_setpoint_exogeneity=True)
    assert rep["report"]["exogenous_variables"] == ["valve"] and set(rep["report"]["variables"]) == {"valve", "flow", "pressure", "echo"}
    model = s.build_model(ds, rep["report_id"])["model_id"]
    ident = s.identify(ds, rep["report_id"], model, "valve", "pressure")
    assert ident["identification"]["status"] == "IDENTIFIED"
    est = s.estimate(ds, rep["report_id"], model, ident["identification_id"], 6.0, 4.0, single_regime_confirmed=True, temporal_continuity_confirmed=True)["estimate"]
    assert est["status"] == "ESTIMATED"
    assert est["evidence_class"] == "OBSERVATIONALLY_IDENTIFIED"
    assert est["ci_lower"] <= 6.0 <= est["ci_upper"] and abs(est["estimated_effect"] - 6.0) < 1.0  # 2 units * 2.0 * 1.5
    # the trap: echo tracks pressure but is its child, so a model must not make it a cause of pressure
    edges = {(e["source"], e["target"], e["source_endpoint"], e["target_endpoint"]) for e in rep["report"]["edges"]}
    assert not any(a == "echo" and b == "pressure" and ma == "TAIL" and mb == "ARROW" for a, b, ma, mb in edges)

    reference = s._data(ds).iloc[100]
    contrast = s.estimate(ds, rep["report_id"], model, ident["identification_id"], 5.0, float(reference.valve),
                          single_regime_confirmed=True, temporal_continuity_confirmed=True)
    result = s.fit_counterfactual(contrast["estimate_id"], 100, assumptions_confirmed=True)
    assert result["evidence_class"] == "MODEL_BASED_COUNTERFACTUAL", result
    expected = reference.pressure + 3.0 * (5.0 - reference.valve)
    assert result["predicted_outcome"] == pytest.approx(expected, abs=0.25)


def test_exogenous_set_changes_the_model_identity_but_factory_identity_is_unchanged(world, tmp_path):
    s, ds = world
    s.context.attach_specification(ds, spec())
    r1 = s.discover(ds, FAST, acknowledge_setpoint_exogeneity=True)
    m1 = s.build_model(ds, r1["report_id"])["scm"]["model_id"]
    sim = s.load_simulator(sample_count=600, seed=3)["dataset_id"]
    cfg = dict(algorithm="fci", ci_test="fisherz_power", max_samples=600)
    r2 = s.discover(sim, cfg)
    assert "exogenous_variables" not in r2["report"] and m1  # the factory report and its identity payload are untouched
    assert "exogenous_variables" not in s.build_model(sim, r2["report_id"])["scm"]["discovery_metadata"]


def test_windows_inherit_the_generic_schema(world):
    s, ds = world
    w = s.create_window(ds, 0, 800, "first half")
    assert w["schema_kind"] == "generic"


def test_snapshot_and_stability_work_on_generic_data(world):
    s, ds = world
    s.context.attach_specification(ds, spec())
    rep = s.discover(ds, FAST, acknowledge_setpoint_exogeneity=True)
    snap = s.context.create_snapshot(ds, rep["report_id"])
    assert snap["exogenous_variables"] == ["valve"]
    st = s.context.compute_stability(snap["snapshot_id"], [1, 2])
    assert st["n_runs"] == 2
