"""Guided 'Factory Cooling Failure' scenario: dataset, ground-truth isolation, hypotheses, REST/MCP parity."""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import re
from importlib import resources
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from twinie.application import scenarios
from twinie.engine.hypotheses import generate_hypotheses
from twinie.engine.simulator.simulator import OBSERVABLE_COLUMNS, FactorySimulator, load_simulator_config
from twinie.integrations.mcp.server import create_server
from twinie_api.main import create_app

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "twinie"
CFG = load_simulator_config(SRC / "configs" / "simulator.yaml")


@pytest.fixture(scope="module")
def frame() -> pd.DataFrame:
    return scenarios.load_canonical_frame()


# ------------------------------------------------------------------ dataset
def test_canonical_csv_shape_values_and_split(frame):
    assert tuple(frame.columns) == OBSERVABLE_COLUMNS and len(OBSERVABLE_COLUMNS) == 8
    assert len(frame) == 6000 and np.isfinite(frame.to_numpy(float)).all() and not frame.duplicated().any()
    assert set(frame["failure"].unique()) <= {0, 1}
    meta = scenarios.scenario_metadata()
    assert meta["windows"]["baseline"]["end"] == meta["windows"]["incident"]["start"] == 5000
    # the incident is real in the data: cooling response weakened, so temperature is higher for the same setpoints
    assert frame["temperature"].iloc[5000:].mean() > frame["temperature"].iloc[:5000].mean()


def test_canonical_csv_is_exactly_what_the_simulator_generates(frame):
    again = FactorySimulator(CFG, seed=42).run(n_samples=6000)
    pd.testing.assert_frame_equal(frame, again, check_exact=False, rtol=0, atol=1e-9)
    raw = (SRC / "scenarios" / "factory_cooling_failure" / "telemetry.csv").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == scenarios.scenario_metadata()["csv_sha256"]


def test_seed_reproducibility_and_variation():
    a, b, c = (FactorySimulator(CFG, seed=s).run(n_samples=500) for s in (11, 11, 12))
    pd.testing.assert_frame_equal(a, b)
    assert not a.equals(c)


def test_tampered_telemetry_is_refused(monkeypatch):
    monkeypatch.setattr(scenarios, "scenario_metadata", lambda: {"csv_sha256": "0" * 64})
    with pytest.raises(RuntimeError, match="hash"):
        scenarios.load_canonical_frame()


# ------------------------------------------------------------------ ground-truth isolation
def test_user_facing_files_carry_no_ground_truth(frame):
    assert "internal_stress" not in frame.columns
    meta_text = (SRC / "scenarios" / "factory_cooling_failure" / "scenario.json").read_text(encoding="utf-8")
    for forbidden in ("causal_graph", "structural_equations", "hidden", "parents", "known_effects", "internal_stress"):
        assert forbidden not in meta_text
    oracle = json.loads((SRC / "evaluation" / "oracle" / "factory_cooling_failure.oracle.json").read_text(encoding="utf-8"))
    assert "causal_graph_parents" in oracle and oracle["PRIVATE"]


def test_no_service_or_engine_code_reads_the_oracle():
    runtime = [p for d in ("application", "integrations", "engine", "intelligence", "memory", "context") for p in (SRC / d).rglob("*.py")]
    offenders = [str(p) for p in runtime if re.search(r"evaluation\.oracle|\.oracle\.json|factory_cooling_failure\.oracle", p.read_text(encoding="utf-8"))]
    assert offenders == []
    assert not list((SRC / "scenarios").rglob("*oracle*"))  # not shipped next to what the app serves


# ------------------------------------------------------------------ hypotheses (pure function, hand-built evidence)
E = lambda a, b, ma="CIRCLE", mb="ARROW": {"source": a, "target": b, "source_endpoint": ma, "target_endpoint": mb, "notation": f"{a} {ma}-{mb} {b}"}
REPORT = {"variables": list(OBSERVABLE_COLUMNS), "edges": [E("coolant_flow", "temperature"), E("machine_load", "temperature")]}
REGIME = {"report": {"distribution_changes": [{"variable": "temperature", "shift_types": ["mean"], "severity": "high",
                                               "evidence": {"ref_mean": 70.0, "cur_mean": 76.0}}],
                     "relationship_changes": [{"variables": ["coolant_flow", "temperature"], "reference_correlation": -0.6,
                                               "current_correlation": -0.3}]}}


def by_id(res):
    return {h["id"]: h for h in res["hypotheses"]}


def test_hypotheses_without_a_regime_comparison_are_inconclusive_not_supported():
    h = by_id(generate_hypotheses(REPORT, None, "temperature"))
    assert h["heat_exchanger"]["status"] == "inconclusive" and h["machine_load"]["status"] == "inconclusive"
    assert any("No incident-window comparison" in m for m in h["machine_load"]["missing_evidence"])


def test_hypotheses_use_only_present_evidence():
    res = generate_hypotheses(REPORT, REGIME, "temperature")
    h = by_id(res)
    assert h["heat_exchanger"]["status"] == "supported" and "-0.60 to -0.30" in " ".join(h["heat_exchanger"]["supporting_evidence"])
    assert h["machine_load"]["status"] == "contradicted"      # machine_load did not shift in this evidence
    assert h["coolant_blockage"]["status"] == "contradicted"  # coolant_flow did not shift
    assert all(x["confidence"] is None for x in res["hypotheses"])  # no defensible scoring method exists


def test_hypotheses_are_omitted_when_their_variables_are_absent():
    rep = {"variables": ["a", "b", "temperature"], "edges": []}
    assert generate_hypotheses(rep, None, "temperature")["hypotheses"] == []


def test_estimate_context_distinguishes_unavailable_from_estimated():
    est = {"status": "ESTIMATED", "treatment": "coolant_setpoint", "outcome": "temperature", "estimated_effect": -3.0}
    assert "model-based" in generate_hypotheses(REPORT, REGIME, "temperature", None, est)["effect_context"]
    ctx = generate_hypotheses(REPORT, REGIME, "temperature", {"status": "UNSUPPORTED"}, None)["effect_context"]
    assert "not estimated" in ctx


# ------------------------------------------------------------------ REST + MCP over the real pipeline
@pytest.fixture(scope="module")
def client(tmp_path_factory):
    return TestClient(create_app(data_dir=tmp_path_factory.mktemp("scn")))


def test_guided_flow_over_rest_uses_the_real_engine(client):
    ds = client.post("/api/scenarios/factory-cooling-failure", json={}).json()
    assert ds["row_count"] == 6000 and ds["synthetic"] is True and ds["scenario"]["origin"] == "canonical"
    assert "synthetic" in ds["scenario"]["data_notice"].lower() and "causal_graph" not in json.dumps(ds)
    fresh = client.post("/api/scenarios/factory-cooling-failure", json={"seed": 3}).json()
    assert fresh["dataset_fingerprint"] != ds["dataset_fingerprint"] and fresh["scenario"]["origin"] == "generated"
    assert client.post("/api/scenarios/factory-cooling-failure", json={}).json()["dataset_fingerprint"] == ds["dataset_fingerprint"]

    did = ds["dataset_id"]
    q = client.post(f"/api/datasets/{did}/quality").json()
    assert q["status"] != "FAIL"
    base = client.post(f"/api/datasets/{did}/windows", json={"start": 0, "end": 5000, "label": "baseline"}).json()
    reg = client.post(f"/api/datasets/{did}/regime", json={"reference_start": 0, "reference_end": 5000,
                                                             "current_start": 5000, "current_end": 6000}).json()
    assert reg["report"]["distribution_changes"], "the incident must be visible to the regime monitor"
    needs = client.post("/api/routing/discovery", json={"dataset_id": base["dataset_id"]}).json()
    assert needs["status"] == "needs_input" and not needs["candidates"]  # routing refuses to guess without a quality check
    client.post(f"/api/datasets/{base['dataset_id']}/quality")
    route = client.post("/api/routing/discovery", json={"dataset_id": base["dataset_id"], "setpoints_exogenous_confirmed": True}).json()
    assert route["candidates"] and route["accepted"] is False  # real candidates; nothing accepted without a human

    d = client.post("/api/discovery", json={"dataset_id": base["dataset_id"], "ci_test": "fisherz_power", "max_samples": 5000,
                                            "enforce_setpoint_tiers": True, "acknowledge_setpoint_exogeneity": True}).json()
    assert d["report"]["edges"] and d["report"]["edge_orientations"]
    # hypotheses read the regime stored for the PARENT dataset
    h = client.post("/api/hypotheses", json={"dataset_id": base["dataset_id"], "report_id": d["report_id"], "outcome": "temperature"}).json()
    ids = {x["id"] for x in h["hypotheses"]}
    assert {"heat_exchanger", "machine_load", "coolant_blockage"} <= ids
    assert all(x["confidence"] is None for x in h["hypotheses"])
    # simulator what-if from the same dataset
    sim = client.post(f"/api/datasets/{did}/simulations", json={"control_variable": "coolant_setpoint", "intervention_value": 30.0}).json()
    assert sim["simulation_only"] is True


def test_mcp_exposes_the_same_scenario_and_hypotheses(tmp_path):
    server = create_server(data_dir=tmp_path)
    call = lambda t, a: asyncio.run(server.call_tool(t, a))[1]
    ds = call("load_factory_scenario", {})
    assert ds["row_count"] == 6000 and ds["scenario"]["scenario_id"] == "factory_cooling_failure"
    assert ds["dataset_fingerprint"] == scenarios_fingerprint()
    base = call("create_window", {"dataset_id": ds["dataset_id"], "start": 0, "end": 5000, "label": "baseline"})
    call("assess_regime_shift", {"dataset_id": ds["dataset_id"], "reference_start": 0, "reference_end": 5000,
                                 "current_start": 5000, "current_end": 6000})
    rep = call("discover_causal_graph", {"dataset_id": base["dataset_id"], "ci_test": "fisherz_power", "max_samples": 5000})
    h = call("generate_hypotheses", {"dataset_id": base["dataset_id"], "report_id": rep["report_id"], "outcome": "temperature"})
    assert h["hypotheses"] and h["method"].startswith("Rule-based")


def scenarios_fingerprint() -> str:
    from twinie.engine.causal_model.builder import compute_dataset_fingerprint  # noqa: PLC0415 - same function the service uses
    return compute_dataset_fingerprint(scenarios.load_canonical_frame())
