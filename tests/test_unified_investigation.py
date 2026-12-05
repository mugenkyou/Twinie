"""Unified investigation (application/workflow.py) end to end, through REST, MCP and the shared service.

One scenario per test: normal operation, data-quality failure, regime change, correlation trap, assumption
handling, insufficient evidence, historical contradiction, memory unavailable, persistence, REST/MCP consistency.
"""
from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path
import shutil

from fastapi.testclient import TestClient
import pytest

from twinie.application.service import TwinieService
from twinie.integrations.mcp.server import create_server
from twinie_api.main import create_app

CUT = 5000  # regime_shift_timestep of config/simulator.yaml
CONFIRM = {"single_regime_confirmed": True, "temporal_continuity_confirmed": True}
Q = {"treatment": "coolant_setpoint", "outcome": "temperature"}


def _rest(client, method: str, path: str, body: dict | None = None, status: int = 200) -> dict:
    r = client.request(method, path, json=body)
    assert r.status_code == status, r.text
    return r.json()


def _stages(run: dict) -> dict[str, str]:
    return {s["stage"]: s["status"] for s in run["stages"]}


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    data_dir = tmp_path_factory.mktemp("twinie_unified")
    app = create_app(data_dir=data_dir)
    client = TestClient(app)
    sim = _rest(client, "POST", "/api/datasets/simulator", {"seed": 42})
    _rest(client, "POST", f"/api/datasets/{sim['dataset_id']}/regime",
          {"reference_start": 0, "reference_end": CUT, "current_start": CUT, "current_end": 2 * CUT})
    pre = _rest(client, "POST", f"/api/datasets/{sim['dataset_id']}/windows", {"start": 0, "end": CUT, "label": "pre"})
    ask = _rest(client, "POST", "/api/investigate",
                {"dataset_id": pre["dataset_id"], **Q, "setpoints_exogenous_confirmed": True})
    decision_id = ask["routing"]["decision_id"]
    _rest(client, "POST", f"/api/routing/decisions/{decision_id}/accept", {"acknowledge_setpoint_exogeneity": True})
    normal = _rest(client, "POST", "/api/investigate",
                   {"dataset_id": pre["dataset_id"], **Q, "routing_decision_id": decision_id, **CONFIRM})
    return dict(data_dir=data_dir, client=client, svc=app.state.service, sim=sim, pre=pre, ask=ask,
                decision_id=decision_id, normal=normal)


# 1 ------------------------------------------------------------------
def test_normal_operation_produces_one_complete_result(env) -> None:
    ask, run = env["ask"], env["normal"]
    assert ask["status"] == "needs_acceptance" and ask["discovery"] is None and ask["estimate"] is None
    assert run["status"] == "completed"
    assert _stages(run) == {"dataset": "ok", "quality": "ok", "regime": "ok", "routing": "ok", "discovery": "ok",
                            "model": "ok", "identification": "ok", "estimation": "ok",
                            "diagnostics": "warning", "simulation": "ok", "memory": "ok", "persistence": "ok"}
    e = run["estimate"]["estimate"]
    assert e["status"] == "ESTIMATED" and e["ci_upper"] < 0  # more coolant, lower temperature
    assert run["identification"]["identification"]["adjustment_set"] == e["adjustment_set"]
    g = run["graph_uncertainty"]
    assert g["edges"] == g["definite_directed"] + g["with_unresolved_endpoints"] + g["bidirected"]
    assert g["with_unresolved_endpoints"] > 0 and "not established causal mechanisms" in g["note"]
    slope = run["diagnostics"]["conditional_slope"]
    assert slope["windows_from"] == "regime_check" and slope["source_dataset_id"] == env["sim"]["dataset_id"]
    assert slope["comparisons"][0]["verdict"] == "slope_differs"  # the simulator degrades cooling at the shift
    assert any("not proof" in x for x in run["limitations"])
    assert run["persistence"]["errors"] == [] and run["investigation_id"] and run["integrity"] == "ok"


# 2 ------------------------------------------------------------------
def test_data_quality_failure_prevents_any_causal_conclusion(env) -> None:
    rows = "\n".join(f"{0.5 + i % 5 / 10},{60 + i % 7},{20 + i % 3}" for i in range(300))
    up = env["client"].post("/api/datasets/upload",
                            files={"file": ("partial.csv", "machine_load,temperature,coolant_flow\n" + rows, "text/csv")})
    assert up.status_code == 200, up.text
    run = _rest(env["client"], "POST", "/api/investigate",
                {"dataset_id": up.json()["dataset_id"], "treatment": "coolant_flow", "outcome": "temperature"})
    assert run["status"] == "abstained" and run["quality"]["status"] == "FAIL"
    assert _stages(run)["quality"] == "abstained" and _stages(run)["discovery"] == "skipped"
    assert run["routing"] is None and run["estimate"] is None and run["abstentions"][0]["stage"] == "quality"


# 3 ------------------------------------------------------------------
def test_data_spanning_a_detected_regime_change_abstains(env) -> None:
    mid = _rest(env["client"], "POST", f"/api/datasets/{env['sim']['dataset_id']}/windows",
                {"start": CUT - 2000, "end": CUT + 2000, "label": "straddle"})
    run = _rest(env["client"], "POST", "/api/investigate", {"dataset_id": mid["dataset_id"], **Q})
    assert run["status"] == "abstained" and run["regime"]["fit"]["verdict"] == "straddles_change"
    assert _stages(run)["regime"] == "abstained" and run["routing"] is None and run["discovery"] is None


# 4 + 5 --------------------------------------------------------------
def test_correlation_trap_is_gated_and_no_assumption_is_added(env) -> None:
    client, pre = env["client"], env["pre"]["dataset_id"]
    ask = _rest(client, "POST", "/api/investigate", {"dataset_id": pre, "treatment": "temperature", "outcome": "failure"})
    d = ask["routing"]
    assert d["selected"]["enforce_setpoint_tiers"] is False  # exogeneity not confirmed, so not assumed
    _rest(client, "POST", f"/api/routing/decisions/{d['decision_id']}/accept", {})
    run = _rest(client, "POST", "/api/investigate", {"dataset_id": pre, "treatment": "temperature", "outcome": "failure",
                                                     "routing_decision_id": d["decision_id"], **CONFIRM})
    ident = run["identification"]["identification"]
    assert ident["status"] == "IDENTIFIED" and ident["implied_null_effect"]
    assert run["estimate"]["estimate"]["status"] == "UNSUPPORTED"
    assert run["estimate"]["estimate"]["estimated_effect"] is None
    assert run["status"] == "abstained" and _stages(run)["estimation"] == "abstained"
    assert run["setpoint_exogeneity_assumed"] is False
    assert not any("NO observed or latent causes" in a for a in run["assumptions"])


def test_setpoint_exogeneity_stays_explicit_and_traceable(env) -> None:
    client, pre = env["client"], env["pre"]["dataset_id"]
    d = _rest(client, "POST", "/api/investigate",
              {"dataset_id": pre, **Q, "setpoints_exogenous_confirmed": True})["routing"]
    assert d["selected"]["enforce_setpoint_tiers"] and not d["accepted"]
    r = client.post(f"/api/routing/decisions/{d['decision_id']}/accept", json={})
    assert r.status_code == 400 and "acknowledge_setpoint_exogeneity" in r.json()["detail"]
    unaccepted = _rest(client, "POST", "/api/investigate", {"dataset_id": pre, **Q, "routing_decision_id": d["decision_id"]})
    assert unaccepted["status"] == "needs_acceptance" and unaccepted["discovery"] is None
    run = env["normal"]
    assert run["setpoint_exogeneity_assumed"] and run["discovery"]["setpoint_exogeneity_assumed"]
    assert any("NO observed or latent causes" in a for a in run["assumptions"])
    assert run["user_confirmations"] == {"routing_decision_id": env["decision_id"], "routing_accepted": True}
    assert "accepted setpoint-exogeneity assumption" in run["graph_uncertainty"]["note"]


# 6 ------------------------------------------------------------------
def test_insufficient_evidence_abstains_with_a_reason(env) -> None:
    client = env["client"]
    tiny = _rest(client, "POST", f"/api/datasets/{env['sim']['dataset_id']}/windows", {"start": 0, "end": 30, "label": "tiny"})
    run = _rest(client, "POST", "/api/investigate", {"dataset_id": tiny["dataset_id"], **Q})
    assert run["status"] == "abstained" and run["routing"]["status"] == "abstained"
    assert _stages(run)["routing"] == "abstained" and run["abstentions"][0]["reason"]
    # the estimator needs the person's single-regime confirmation; it is never assumed for them
    unconfirmed = _rest(client, "POST", "/api/investigate",
                        {"dataset_id": env["pre"]["dataset_id"], **Q, "routing_decision_id": env["decision_id"]})
    assert unconfirmed["status"] == "abstained" and _stages(unconfirmed)["estimation"] == "abstained"
    assert "single_regime_confirmed" in unconfirmed["headline"]
    assert unconfirmed["estimate"]["estimate"]["estimated_effect"] is None


# 7 ------------------------------------------------------------------
def test_historical_contradiction_is_reported_without_changing_the_result(env) -> None:
    svc = env["svc"]
    saved = svc.get_investigation(env["normal"]["investigation_id"])
    old = {k: v for k, v in copy.deepcopy(saved).items() if k not in ("integrity", "integrity_sha256", "record_version")}
    e = old["estimate"]["estimate"]
    e["estimated_effect"], e["ci_lower"], e["ci_upper"] = -e["estimated_effect"], -e["ci_upper"], -e["ci_lower"]
    old.update(investigation_id="inv_hist0000001", model_id="m_historical", created_at="2026-01-01T00:00:00+00:00")
    svc.investigations.add(old)
    run = _rest(env["client"], "POST", "/api/investigate", {"dataset_id": env["pre"]["dataset_id"], **Q,
                                                            "routing_decision_id": env["decision_id"], **CONFIRM})
    assert run["contradictions"] and _stages(run)["memory"] == "warning"
    for k in ("estimated_effect", "ci_lower", "ci_upper", "adjustment_set"):
        assert run["estimate"]["estimate"][k] == env["normal"]["estimate"]["estimate"][k]
    assert run["discovery"]["report"]["edges"] == env["normal"]["discovery"]["report"]["edges"]


# 8 ------------------------------------------------------------------
def test_memory_failure_leaves_the_analysis_intact(env, monkeypatch) -> None:
    def broken(*a, **k):
        raise RuntimeError("ledger offline")

    monkeypatch.setattr(env["svc"].memory, "context", broken)
    run = env["svc"].investigate(env["pre"]["dataset_id"], **Q, routing_decision_id=env["decision_id"], **CONFIRM)
    assert run["status"] == "completed" and _stages(run)["memory"] == "failed"
    assert "ledger offline" in run["memory_context"]["error"]
    assert run["estimate"]["estimate"]["estimated_effect"] == env["normal"]["estimate"]["estimate"]["estimated_effect"]


# 9 ------------------------------------------------------------------
def test_saved_runs_survive_restart_and_detect_tampering(env, tmp_path) -> None:
    run_id = env["normal"]["run_id"]
    fresh = TwinieService(env["data_dir"])
    assert fresh.get_investigation_run(run_id)["integrity"] == "ok"
    assert fresh.get_investigation_run(run_id)["estimate"] == env["normal"]["estimate"]
    assert any(r["run_id"] == run_id for r in fresh.list_investigation_runs(env["pre"]["dataset_id"]))
    copy_dir = tmp_path / "investigation_runs"
    shutil.copytree(Path(env["data_dir"]) / "investigation_runs", copy_dir)
    path = copy_dir / f"{run_id}.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["estimate"]["estimate"]["estimated_effect"] = 0.0
    path.write_text(json.dumps(record), encoding="utf-8")
    assert TwinieService(tmp_path).get_investigation_run(run_id)["integrity"] == "mismatch"
    r = env["client"].get("/api/investigate/runs/run_doesnotexist")
    assert r.status_code == 404


# 10 -----------------------------------------------------------------
def test_rest_and_mcp_give_the_same_scientific_result(env, tmp_path) -> None:
    server = create_server(tmp_path)

    def call(tool: str, args: dict) -> dict:
        return asyncio.run(server.call_tool(tool, args))[1]

    sim = call("load_telemetry", {"source": "simulator", "seed": 42})
    call("assess_regime_shift", {"dataset_id": sim["dataset_id"], "reference_start": 0, "reference_end": CUT,
                                 "current_start": CUT, "current_end": 2 * CUT})
    pre = call("create_window", {"dataset_id": sim["dataset_id"], "start": 0, "end": CUT, "label": "pre"})
    ask = call("run_investigation", {"dataset_id": pre["dataset_id"], **Q, "setpoints_exogenous_confirmed": True})
    assert ask["status"] == "needs_acceptance"
    call("accept_routing_decision", {"decision_id": ask["routing"]["decision_id"],
                                     "acknowledge_setpoint_exogeneity": True})
    run = call("run_investigation", {"dataset_id": pre["dataset_id"], **Q,
                                     "routing_decision_id": ask["routing"]["decision_id"], **CONFIRM})
    rest = env["normal"]
    assert run["status"] == rest["status"] and _stages(run) == _stages(rest)
    assert run["routing"]["selected"] == rest["routing"]["selected"]
    assert run["discovery"]["report"]["edges"] == rest["discovery"]["report"]["edges"]
    for k in ("estimated_effect", "ci_lower", "ci_upper", "adjustment_set", "status"):
        assert run["estimate"]["estimate"][k] == rest["estimate"]["estimate"][k]
    assert run["diagnostics"]["conditional_slope"]["comparisons"] == rest["diagnostics"]["conditional_slope"]["comparisons"]
    assert call("get_investigation_run", {"run_id": run["run_id"]})["integrity"] == "ok"
    assert [r["run_id"] for r in call("list_investigation_runs", {"dataset_id": pre["dataset_id"]})["runs"]][0] == run["run_id"]


def test_bad_requests_are_errors_not_abstentions(env) -> None:
    client, pre = env["client"], env["pre"]["dataset_id"]
    assert client.post("/api/investigate", json={"dataset_id": pre, "treatment": "x", "outcome": "temperature"}).status_code == 400
    assert client.post("/api/investigate", json={"dataset_id": pre, "treatment": "temperature",
                                                 "outcome": "temperature"}).status_code == 400
    bad_window = {"dataset_id": pre, **Q, "diagnostic_windows": [{"start": 0, "end": 10}, {"start": 10, "end": 99999}]}
    assert client.post("/api/investigate", json=bad_window).status_code == 400
    other = _rest(client, "POST", "/api/datasets/simulator", {"seed": 7})
    r = client.post("/api/investigate", json={"dataset_id": other["dataset_id"], **Q, "routing_decision_id": env["decision_id"]})
    assert r.status_code == 400 and "another dataset" in r.json()["detail"]
