"""Twinie HTTP API: unit, integration, error-path and end-to-end workflow tests (apps/api/twinie_api)."""
from __future__ import annotations

from dataclasses import asdict
import io
from pathlib import Path
import subprocess
import sys

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from twinie.engine.discovery.config import DiscoveryConfig
from twinie.engine.simulator import load_simulator_config
from twinie.intelligence.routing import known_estimate_caveats, route_discovery
from twinie_api.main import create_app

ROOT = Path(__file__).resolve().parents[2]
CFG = load_simulator_config(ROOT / "config" / "simulator.yaml")
RECOMMENDED = dict(algorithm="fci", ci_test="fisherz_power", max_samples=CFG.regime_shift_timestep,
                   enforce_setpoint_tiers=True, acknowledge_setpoint_exogeneity=True)


@pytest.fixture(scope="module")
def data_dir(tmp_path_factory) -> Path:
    return tmp_path_factory.mktemp("twinie_data")


@pytest.fixture(scope="module")
def client(data_dir) -> TestClient:
    return TestClient(create_app(data_dir=data_dir, max_upload_bytes=2**20))


@pytest.fixture(scope="module")
def sim(client) -> dict:
    return client.post("/api/datasets/simulator", json={"seed": 42}).json()


@pytest.fixture(scope="module")
def pre(client, sim) -> dict:
    """The pre-shift window the Phase 2 tests use (rows [0, regime_shift_timestep))."""
    w = client.post(f"/api/datasets/{sim['dataset_id']}/windows",
                    json={"start": 0, "end": CFG.regime_shift_timestep, "label": "pre_shift"}).json()
    assert client.post(f"/api/datasets/{w['dataset_id']}/quality").json()["status"] == "PASS"
    return w


def _csv(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode()


def _upload(client, content: bytes, name: str = "t.csv"):
    return client.post("/api/datasets/upload", files={"file": (name, content, "text/csv")})


def _chain(client, ds: dict, discovery: dict, treatment: str, outcome: str) -> tuple[dict, dict, dict]:
    d = client.post("/api/discovery", json={"dataset_id": ds["dataset_id"], **discovery})
    assert d.status_code == 200, d.text
    d = d.json()
    m = client.post("/api/models", json={"dataset_id": ds["dataset_id"], "report_id": d["report_id"]}).json()
    i = client.post("/api/identifications", json={
        "dataset_id": ds["dataset_id"], "report_id": d["report_id"], "model_id": m["model_id"],
        "treatment": treatment, "outcome": outcome}).json()
    return d, m, i


def _estimate(client, ds, d, m, i, target, baseline):
    return client.post("/api/estimates", json={
        "dataset_id": ds["dataset_id"], "report_id": d["report_id"], "model_id": m["model_id"],
        "identification_id": i["identification_id"], "target_value": target, "baseline_value": baseline,
        "single_regime_confirmed": True, "temporal_continuity_confirmed": True})


# ------------------------------------------------------------------ health and telemetry
def test_health(client) -> None:
    body = client.get("/api/health").json()
    assert body["status"] == "ok" and body["service"] == "twinie-api"


def test_simulator_returns_only_observable_columns(sim) -> None:
    assert sim["row_count"] == CFG.n_observations and sim["synthetic"] is True
    assert set(sim["columns"]) == {"machine_load_setpoint", "machine_load", "coolant_setpoint", "coolant_flow",
                                   "temperature", "vibration", "pressure", "failure"}


def test_preview_is_json_safe_with_missing_values(client, sim) -> None:
    rows = client.get(f"/api/datasets/{sim['dataset_id']}/preview?limit=40").json()["rows"]
    df = pd.DataFrame(rows)
    df.loc[3, "temperature"] = None
    up = _upload(client, _csv(df)).json()
    assert up["missing"]["temperature"] == 1 and up["synthetic"] is False
    prev = client.get(f"/api/datasets/{up['dataset_id']}/preview?limit=5").json()
    assert prev["rows"][3]["temperature"] is None and prev["series"]["temperature"][3] is None
    q = client.post(f"/api/datasets/{up['dataset_id']}/quality").json()
    assert q["status"] in {"WARNING", "FAIL"} and q["issues"]


@pytest.mark.parametrize("name,content,code,match", [
    ("t.txt", b"temperature\n1\n", 400, "must be a .csv"),
    ("t.csv", b"", 400, "Unable to parse CSV"),
    ("t.csv", b"temperature,failure\n", 400, "no rows"),
    ("t.csv", b"temperature,internal_stress\n1,2\n", 400, "non-observable"),
    ("t.csv", b"temperature,timestep\n1,2\n", 400, "non-observable"),
    ("t.csv", b"temperature,secret\n1,2\n", 400, "non-observable"),
    ("t.csv", b"temperature,failure\nhot,0\n", 400, "non-numeric"),
    ("t.csv", b"temperature\n" + b"1.0\n" * 300_000, 413, "upload limit"),
])
def test_invalid_uploads_are_rejected(client, name, content, code, match) -> None:
    r = _upload(client, content, name)
    assert r.status_code == code and match in r.json()["detail"]


def test_window_validation(client, sim) -> None:
    sid = sim["dataset_id"]
    assert client.post(f"/api/datasets/{sid}/windows", json={"start": 0, "end": 10**7}).status_code == 400
    assert client.post(f"/api/datasets/{sid}/windows", json={"start": 5, "end": 5}).status_code == 422
    assert client.post("/api/datasets/ds_missing/windows", json={"start": 0, "end": 5}).status_code == 404
    w = client.post(f"/api/datasets/{sid}/windows", json={"start": 100, "end": 300}).json()
    assert w["row_count"] == 200 and w["parent_dataset_id"] == sid and w["window"] == {"start": 100, "end": 300}


def test_regime_assessment_and_its_errors(client, sim) -> None:
    sid = sim["dataset_id"]
    half = CFG.n_observations // 2
    ok = client.post(f"/api/datasets/{sid}/regime", json=dict(
        reference_start=0, reference_end=half, current_start=half, current_end=CFG.n_observations))
    assert ok.status_code == 200 and ok.json()["report"]["status"] == "CHANGE_DETECTED"
    overlap = client.post(f"/api/datasets/{sid}/regime", json=dict(
        reference_start=0, reference_end=600, current_start=500, current_end=900))
    assert overlap.status_code == 400 and "overlap" in overlap.json()["detail"]
    assert client.get(f"/api/datasets/{sid}/regime").json()["report"]["status"] == "CHANGE_DETECTED"


# ------------------------------------------------------------------ routing
def test_routing_requires_quality_and_never_assumes_exogeneity(client, pre) -> None:
    fresh = client.post(f"/api/datasets/{pre['dataset_id']}/windows", json={"start": 0, "end": 1000}).json()
    unassessed = client.post("/api/routing/discovery", json={"dataset_id": fresh["dataset_id"]}).json()
    assert unassessed["selected"] is None and unassessed["status"] == "needs_input" and unassessed["adaptive"] is True

    default = client.post("/api/routing/discovery", json={"dataset_id": pre["dataset_id"]}).json()
    assert default["selected"] == asdict(DiscoveryConfig())
    assert any("setpoint-exogeneity" in r["reason"] for r in default["rejected"])

    confirmed = client.post("/api/routing/discovery",
                            json={"dataset_id": pre["dataset_id"], "setpoints_exogenous_confirmed": True}).json()
    sel = confirmed["selected"]
    assert sel["ci_test"] == "fisherz_power" and sel["enforce_setpoint_tiers"] is True
    assert sel["max_samples"] == pre["row_count"] and sel["min_detectable_effect"] == 0.05
    assert any("no observed or latent causes" in a.lower() for a in confirmed["assumptions"])
    assert confirmed["rejected"] and all(r["reason"] for r in confirmed["rejected"])


def test_routing_abstains_on_failed_quality_and_without_setpoints() -> None:
    cols = ["temperature", "failure"]
    assert route_discovery(columns=cols, n_rows=5, data_quality_status="FAIL",
                           setpoints_exogenous_confirmed=True).selected is None
    no_sp = route_discovery(columns=cols, n_rows=500, data_quality_status="PASS", setpoints_exogenous_confirmed=True)
    assert no_sp.selected["enforce_setpoint_tiers"] is False
    assert any("lacks setpoint columns" in r for r in no_sp.rationale)


def test_known_caveats() -> None:
    assert known_estimate_caveats(treatment="machine_load_setpoint", enforce_setpoint_tiers=True,
                                  ci_test="fisherz_power")
    assert known_estimate_caveats(treatment="coolant_setpoint", enforce_setpoint_tiers=True,
                                  ci_test="fisherz_power") == []
    assert known_estimate_caveats(treatment="coolant_setpoint", enforce_setpoint_tiers=True, ci_test="kci")


# ------------------------------------------------------------------ discovery configuration (Phase 2)
def test_discovery_configuration_errors(client, pre) -> None:
    pid = pre["dataset_id"]
    bad_combo = client.post("/api/discovery", json={"dataset_id": pid, "algorithm": "pc", "ci_test": "kci"})
    assert bad_combo.status_code == 400 and "combination" in bad_combo.json()["detail"]
    silent = client.post("/api/discovery", json={"dataset_id": pid, "ci_test": "fisherz_power",
                                                 "enforce_setpoint_tiers": True})
    assert silent.status_code == 422 and "acknowledge_setpoint_exogeneity" in silent.text
    assert client.post("/api/discovery", json={"dataset_id": pid, "ci_test": "nope"}).status_code == 422
    assert client.post("/api/discovery", json={"dataset_id": pid, "max_samples": 3}).status_code == 400
    assert client.post("/api/discovery", json={"dataset_id": "ds_nope"}).status_code == 404


def test_power_aware_parameters_reach_the_engine_and_are_recorded(client, pre) -> None:
    body = {"dataset_id": pre["dataset_id"], "ci_test": "fisherz_power", "min_detectable_effect": 0.1,
            "effective_sample_size": False, "max_samples": 1200}
    d = client.post("/api/discovery", json=body).json()
    assert d["config"] == asdict(DiscoveryConfig(ci_test="fisherz_power", min_detectable_effect=0.1,
                                                 effective_sample_size=False, max_samples=1200))
    assert d["report"]["ci_test"] == "fisherz_power" and d["report"]["n_rows_used"] == 1200
    assert any("coefficient of 0.1 " in a for a in d["report"]["assumptions"])
    assert d["setpoint_exogeneity_assumed"] is False and d["report"]["regime_label"] == "pre_shift"
    assert client.post("/api/discovery", json=body).json()["report_id"] == d["report_id"]  # seeded: reused


def test_omitted_method_keeps_the_kci_default() -> None:
    from twinie_api import schemas as S
    assert S.DiscoveryRequest(dataset_id="ds_x").ci_test == "kci" == DiscoveryConfig().ci_test


def test_orientation_provenance_is_returned_and_never_stale(client, pre) -> None:
    base = {"dataset_id": pre["dataset_id"], "ci_test": "fisherz_power", "max_samples": 800}
    off = client.post("/api/discovery", json=base).json()["report"]
    on = client.post("/api/discovery", json={**base, "enforce_setpoint_tiers": True,
                                             "acknowledge_setpoint_exogeneity": True}).json()["report"]
    assert off["observational_edges"] is None and len(off["edge_orientations"]) == len(off["edges"])
    assert all(o["orientation_source"] != "background_knowledge" for o in off["edge_orientations"])
    assert on["observational_edges"] == off["edges"]  # the tiers-off result is preserved, not re-labelled
    assert any(o["orientation_source"] == "background_knowledge" for o in on["edge_orientations"])


# ------------------------------------------------------------------ end-to-end investigations
def test_successful_investigation_end_to_end(client, pre, data_dir) -> None:
    from twinie.evaluation.structural_oracle import structural_do_contrast  # test-side oracle only

    d, m, i = _chain(client, pre, RECOMMENDED, "coolant_setpoint", "temperature")
    assert d["setpoint_exogeneity_assumed"] is True
    assert any("no observed or latent causes" in a for a in d["report"]["assumptions"])
    ident = i["identification"]
    assert ident["status"] == "IDENTIFIED" and not ident["implied_null_effect"]
    assert ident["adjustment_set"] is not None

    e = _estimate(client, pre, d, m, i, 26.1, 22.5).json()
    est = e["estimate"]
    truth = structural_do_contrast(CFG, "pre_shift", "coolant_setpoint", 26.1, 22.5)["temperature"]
    assert est["status"] == "ESTIMATED" and est["ci_lower"] <= truth <= est["ci_upper"]
    assert est["evidence_class"] == "SIMULATOR_ONLY"
    assert est["adjustment_set"] == ident["adjustment_set"] and e["known_caveats"] == []

    inv = client.post("/api/investigations", json={
        "title": "coolant -> temperature", "dataset_id": pre["dataset_id"], "report_id": d["report_id"],
        "model_id": m["model_id"], "identification_id": i["identification_id"], "estimate_id": e["estimate_id"]})
    assert inv.status_code == 200, inv.text
    inv = inv.json()
    assert inv["setpoint_exogeneity_assumed"] is True and inv["estimate_status"] == "ESTIMATED"
    assert inv["discovery"]["config"]["ci_test"] == "fisherz_power"
    assert inv["data_quality"]["status"] == "PASS"
    assert inv["dataset"]["parent_dataset_id"] is not None  # telemetry -> window lineage kept

    # Reopen from disk in a fresh API process state.
    reopened = TestClient(create_app(data_dir=data_dir))
    assert inv["investigation_id"] in [s["investigation_id"] for s in reopened.get("/api/investigations").json()]
    again = reopened.get(f"/api/investigations/{inv['investigation_id']}").json()
    assert again["estimate"]["estimate"]["estimated_effect"] == est["estimated_effect"]
    assert again["estimate"]["estimate"]["evidence_class"] == "SIMULATOR_ONLY"


def test_unsupported_effect_abstains_end_to_end(client, pre) -> None:
    d, m, i = _chain(client, pre, RECOMMENDED, "temperature", "failure")
    assert i["identification"]["status"] != "IDENTIFIED" and i["identification"]["reasoning"]
    e = _estimate(client, pre, d, m, i, 80.0, 70.0).json()["estimate"]
    assert e["status"] == "UNSUPPORTED" and e["estimated_effect"] is None and e["ci_lower"] is None
    assert e["evidence_class"] == "UNSUPPORTED_EFFECT"
    assert e["reasoning"]


def test_correlation_trap_is_gated_under_default_config(client, pre) -> None:
    """Default FCI/KCI identifies temperature -> failure with an implied null; the gate must abstain."""
    d, m, i = _chain(client, pre, {}, "temperature", "failure")
    assert d["config"] == asdict(DiscoveryConfig())  # defaults unchanged
    ident = i["identification"]
    assert ident["status"] == "IDENTIFIED" and ident["implied_null_effect"] is True
    rows = client.get(f"/api/datasets/{pre['dataset_id']}/preview?limit=200").json()["series"]["temperature"]
    t = pd.Series(rows, dtype=float)
    e = _estimate(client, pre, d, m, i, float(t.mean() + t.std()), None).json()["estimate"]
    assert e["status"] != "ESTIMATED" and e["estimated_effect"] is None


def test_model_identity_is_content_based_without_api_workaround(client) -> None:
    """Phase 3.5: model_id comes from the engine (data, graph with marks, delta, config); no API suffix.

    Identical data and config loaded twice give one model, registered under both lineages without error.
    A different delta gives a different model.
    """
    a = client.post("/api/datasets/simulator", json={"seed": 7, "sample_count": 600}).json()
    b = client.post("/api/datasets/simulator", json={"seed": 7, "sample_count": 600}).json()
    assert a["dataset_fingerprint"] == b["dataset_fingerprint"] and a["dataset_id"] != b["dataset_id"]
    ids = {}
    for ds, delta in ((a, 0.05), (a, 0.1), (b, 0.05)):
        d = client.post("/api/discovery", json={"dataset_id": ds["dataset_id"], "ci_test": "fisherz_power",
                                                "max_samples": 600, "min_detectable_effect": delta}).json()
        assert d["report"]["min_detectable_effect"] == delta and d["report"]["effective_sample_size"] is True
        m = client.post("/api/models", json={"dataset_id": ds["dataset_id"], "report_id": d["report_id"]})
        assert m.status_code == 200, m.text
        scm = m.json()["scm"]
        assert scm["data_provenance"]["dataset_version"] is None
        assert scm["discovery_metadata"]["min_detectable_effect"] == delta
        ids[(ds["dataset_id"], delta)] = (m.json()["model_id"], d["report_id"])
        # the shared model is usable from each lineage
        ident = client.post("/api/identifications", json={
            "dataset_id": ds["dataset_id"], "report_id": d["report_id"], "model_id": m.json()["model_id"],
            "treatment": "coolant_setpoint", "outcome": "temperature"})
        assert ident.status_code == 200, ident.text
    assert ids[(a["dataset_id"], 0.05)][0] == ids[(b["dataset_id"], 0.05)][0]
    assert ids[(a["dataset_id"], 0.05)][0] != ids[(a["dataset_id"], 0.1)][0]


def test_investigation_lineage_mismatch_is_rejected(client, pre, sim) -> None:
    d, m, i = _chain(client, pre, RECOMMENDED, "coolant_setpoint", "temperature")
    bad = client.post("/api/investigations", json={
        "title": "x", "dataset_id": sim["dataset_id"], "report_id": d["report_id"], "model_id": m["model_id"],
        "identification_id": i["identification_id"]})
    assert bad.status_code == 400 and "lineage" in bad.json()["detail"]
    assert client.get("/api/investigations/inv_nope").status_code == 404


def test_identification_errors(client, pre) -> None:
    d, m, _ = _chain(client, pre, RECOMMENDED, "coolant_setpoint", "temperature")
    base = {"dataset_id": pre["dataset_id"], "report_id": d["report_id"], "model_id": m["model_id"]}
    same = client.post("/api/identifications", json={**base, "treatment": "failure", "outcome": "failure"})
    assert same.status_code == 400 and "distinct" in same.json()["detail"]
    unknown = client.post("/api/identifications", json={**base, "treatment": "x", "outcome": "failure"})
    assert unknown.status_code == 400
    assert client.post("/api/identifications", json={**base, "model_id": "bad id", "treatment": "a",
                                                      "outcome": "b"}).status_code == 422


def test_api_does_not_load_evaluation_or_oracle_code() -> None:
    code = ("import sys, twinie_api.main; "
            "bad = [m for m in sys.modules if m.startswith('twinie.evaluation')]; "
            "assert not bad, bad")
    env_path = f"{ROOT / 'src'}{';' if sys.platform == 'win32' else ':'}{ROOT / 'apps' / 'api'}"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         env={**__import__('os').environ, "PYTHONPATH": env_path})
    assert out.returncode == 0, out.stderr


def test_cors_allows_configured_and_default_origins(tmp_path, monkeypatch) -> None:
    default_client = TestClient(create_app(data_dir=tmp_path))
    ok_local = default_client.options(
        "/api/health",
        headers={"Origin": "http://127.0.0.1:5173", "Access-Control-Request-Method": "GET"},
    )
    assert ok_local.status_code == 200
    assert ok_local.headers.get("access-control-allow-origin") == "http://127.0.0.1:5173"

    blocked_default = default_client.get("/api/health", headers={"Origin": "https://twinie.vercel.app"})
    assert blocked_default.status_code == 200
    assert "access-control-allow-origin" not in blocked_default.headers

    monkeypatch.setenv("TWINIE_CORS_ORIGINS", "https://twinie.vercel.app/")
    monkeypatch.setenv("TWINIE_CORS_ORIGIN_REGEX", r"https://twinie-.*\.vercel\.app")
    prod_client = TestClient(create_app(data_dir=tmp_path))
    allowed_exact = prod_client.get("/api/health", headers={"Origin": "https://twinie.vercel.app"})
    assert allowed_exact.headers.get("access-control-allow-origin") == "https://twinie.vercel.app"
    allowed_preview = prod_client.options(
        "/api/datasets/simulator",
        headers={"Origin": "https://twinie-git-main.vercel.app", "Access-Control-Request-Method": "POST"},
    )
    assert allowed_preview.status_code == 200
    assert allowed_preview.headers.get("access-control-allow-origin") == "https://twinie-git-main.vercel.app"


# ------------------------------------------------------------------ effect validation against the simulator
def test_true_coolant_effect_is_analytic_and_matches_the_structural_oracle() -> None:
    from twinie.evaluation.structural_oracle import structural_do_contrast

    eq = CFG.structural_equations
    # temperature = ... - coolant_coeff * coolant_flow, coolant_flow = tracking_gain * coolant_setpoint (no clipping in range)
    analytic = -CFG.coolant_coefficients.initial * eq.coolant_tracking_gain * (24.76 - 21.20)
    assert analytic == pytest.approx(-3.026, abs=1e-3)  # the "about -3.03" quoted in the investigation notes
    oracle = structural_do_contrast(CFG, "pre_shift", "coolant_setpoint", 24.76, 21.20)["temperature"]
    assert oracle == pytest.approx(analytic, abs=0.03)  # Monte-Carlo noise of the oracle only


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_estimate_recovers_the_true_effect_across_seeds(client, seed) -> None:
    from twinie.evaluation.structural_oracle import structural_do_contrast

    sim = client.post("/api/datasets/simulator", json={"seed": seed}).json()
    pre_ds = client.post(f"/api/datasets/{sim['dataset_id']}/windows",
                         json={"start": 0, "end": CFG.regime_shift_timestep, "label": "pre_shift"}).json()
    d, m, i = _chain(client, pre_ds, RECOMMENDED, "coolant_setpoint", "temperature")
    est = _estimate(client, pre_ds, d, m, i, 24.76, 21.20).json()["estimate"]
    truth = structural_do_contrast(CFG, "pre_shift", "coolant_setpoint", 24.76, 21.20)["temperature"]
    assert est["status"] == "ESTIMATED" and est["estimated_effect"] < 0  # sign: more coolant setpoint cools
    # Tolerance 0.3 (~10% of the true effect) is wider than the spread seen over seeds; the interval itself is not asserted
    # to cover the truth for every seed, since a 95% interval is expected to miss sometimes.
    assert est["estimated_effect"] == pytest.approx(truth, abs=0.3)


def test_unavailable_estimate_is_not_a_zero_effect(client, pre) -> None:
    d, m, i = _chain(client, pre, RECOMMENDED, "temperature", "failure")
    e = _estimate(client, pre, d, m, i, 80.0, 70.0).json()["estimate"]
    assert e["status"] != "ESTIMATED"
    assert e["estimated_effect"] is None and e["ci_lower"] is None and e["ci_upper"] is None


def test_identification_rejects_unknown_variables(client, pre) -> None:
    d = client.post("/api/discovery", json={"dataset_id": pre["dataset_id"], **RECOMMENDED}).json()
    m = client.post("/api/models", json={"dataset_id": pre["dataset_id"], "report_id": d["report_id"]}).json()
    r = client.post("/api/identifications", json={"dataset_id": pre["dataset_id"], "report_id": d["report_id"],
                                                  "model_id": m["model_id"], "treatment": "no_such_column", "outcome": "temperature"})
    assert r.status_code == 400 and "Unknown treatment/outcome variable" in r.json()["detail"]
