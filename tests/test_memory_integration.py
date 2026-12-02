"""Phase 4 integration: memory alongside the real analysis chain, through the service, REST and MCP."""
from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi.testclient import TestClient
from mcp.server.fastmcp.exceptions import ToolError
import pytest

from twinie.engine.simulator import load_simulator_config
from twinie.integrations.mcp.server import create_server
from twinie_api.main import create_app

ROOT = Path(__file__).resolve().parents[1]
CUT = load_simulator_config(ROOT / "config" / "simulator.yaml").regime_shift_timestep
DISCOVERY = dict(algorithm="fci", ci_test="fisherz_power", max_samples=CUT, enforce_setpoint_tiers=True,
                 acknowledge_setpoint_exogeneity=True)
CONFIRM = dict(single_regime_confirmed=True, temporal_continuity_confirmed=True)


def _rest(client, method: str, path: str, body: dict | None = None, **params) -> dict:
    r = client.request(method, path, json=body, params=params or None)
    assert r.status_code == 200, r.text
    return r.json()


def _mcp(server, tool: str, args: dict) -> dict:
    return asyncio.run(server.call_tool(tool, args))[1]


def _chain(client, ds_id: str, treatment: str, outcome: str, target: float, baseline: float) -> dict:
    d = _rest(client, "POST", "/api/discovery", {"dataset_id": ds_id, **DISCOVERY})
    m = _rest(client, "POST", "/api/models", {"dataset_id": ds_id, "report_id": d["report_id"]})
    lineage = {"dataset_id": ds_id, "report_id": d["report_id"], "model_id": m["model_id"]}
    i = _rest(client, "POST", "/api/identifications", {**lineage, "treatment": treatment, "outcome": outcome})
    e = _rest(client, "POST", "/api/estimates", {**lineage, "identification_id": i["identification_id"],
                                                 "target_value": target, "baseline_value": baseline, **CONFIRM})
    return {**lineage, "identification": i, "estimate": e}


def _save(client, c: dict, title: str) -> dict:
    return _rest(client, "POST", "/api/investigations", {
        "title": title, "dataset_id": c["dataset_id"], "report_id": c["report_id"], "model_id": c["model_id"],
        "identification_id": c["identification"]["identification_id"], "estimate_id": c["estimate"]["estimate_id"]})


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    data_dir = tmp_path_factory.mktemp("twinie_memory")
    client = TestClient(create_app(data_dir=data_dir))
    sim = _rest(client, "POST", "/api/datasets/simulator", {"seed": 42})
    pre = _rest(client, "POST", f"/api/datasets/{sim['dataset_id']}/windows", {"start": 0, "end": CUT, "label": "pre_shift"})
    first = _chain(client, pre["dataset_id"], "coolant_setpoint", "temperature", 26.1, 22.5)
    trap = _chain(client, pre["dataset_id"], "temperature", "failure", 1.0, 0.0)
    return dict(data_dir=data_dir, client=client, sim=sim, pre=pre, first=first, trap=trap)


def test_live_results_carry_advisory_memory_context(env) -> None:
    ctx = env["first"]["estimate"]["memory_context"]
    assert ctx["advisory"] is True and ctx["error"] is None and ctx["claims"] == []  # nothing saved yet
    assert "did not change" in ctx["note"]
    assert env["first"]["identification"]["memory_context"]["error"] is None
    assert env["first"]["estimate"]["estimate"]["status"] == "ESTIMATED"


def test_save_registers_evidence_and_memory_is_retrieved_next_time(env) -> None:
    client, first = env["client"], env["first"]
    saved = _save(client, first, "coolant effect")
    assert "memory_context" not in saved  # saved records keep their Phase 3.5 shape
    assert (env["data_dir"] / "investigations" / f"{saved['investigation_id']}.json").exists()
    trap_saved = _save(client, env["trap"], "correlation trap")

    found = _rest(client, "GET", "/api/memory/claims", treatment="coolant_setpoint", outcome="temperature",
                  dataset_id=env["pre"]["dataset_id"])
    (claim,) = found["claims"]
    assert claim["status"] == "supported" and claim["directions"] == ["negative"]
    (ev,) = claim["evidence"]
    assert ev["investigation_id"] == saved["investigation_id"] and ev["model_id"] == first["model_id"]
    assert ev["estimated_effect"] == first["estimate"]["estimate"]["estimated_effect"]
    assert ev["setpoint_exogeneity_assumed"] is True and ev["regime"]["regime_label"] == "pre_shift"
    assert claim["regime_vs_current"][ev["evidence_id"]]["verdict"] == "compatible"

    trap = _rest(client, "GET", "/api/memory/claims", treatment="temperature", outcome="failure")["claims"][0]
    assert trap["status"] == "unidentified"  # the correlation trap never becomes a supported claim
    assert trap["evidence"][0]["investigation_id"] == trap_saved["investigation_id"]

    # running the same question again retrieves the saved finding; the same estimate is not a contradiction
    again = _chain(client, env["pre"]["dataset_id"], "coolant_setpoint", "temperature", 26.1, 22.5)
    ctx = again["estimate"]["memory_context"]
    assert [c["claim_id"] for c in ctx["claims"]] == [claim["claim_id"]]
    assert ctx["contradictions_with_current"] == []
    assert again["estimate"]["estimate"] == first["estimate"]["estimate"]  # memory never changes the analysis

    # the post-shift window is a different operating regime: warned, not invalidated
    post = _rest(client, "POST", f"/api/datasets/{env['sim']['dataset_id']}/windows",
                 {"start": CUT, "end": env["sim"]["row_count"], "label": "post_shift"})
    view = _rest(client, "GET", f"/api/memory/claims/{claim['claim_id']}", dataset_id=post["dataset_id"])
    assert view["status"] == "supported" and view["regime_vs_current"][ev["evidence_id"]]["verdict"] == "different"

    # saving the identical analysis again adds no duplicate evidence
    _save(client, again, "repeat")
    assert len(_rest(client, "GET", "/api/memory/evidence", claim_id=claim["claim_id"])) == 1


def test_memory_survives_restart_and_is_shared_with_mcp(env) -> None:
    client = TestClient(create_app(data_dir=env["data_dir"]))
    claims = _rest(client, "GET", "/api/memory/claims")["claims"]
    assert {c["status"] for c in claims} == {"supported", "unidentified"}
    assert _rest(client, "GET", "/api/memory/contradictions") == []

    server = create_server(env["data_dir"])
    found = _mcp(server, "search_causal_memory", {"variables": ["coolant_setpoint"]})
    assert [c["treatment"] for c in found["claims"]] == ["coolant_setpoint"]
    claim_id = found["claims"][0]["claim_id"]
    assert _mcp(server, "get_causal_claim", {"claim_id": claim_id})["status"] == "supported"
    assert _mcp(server, "list_memory_contradictions", {}) == {"contradictions": []}
    with pytest.raises(ToolError, match="Unknown claim_id"):
        _mcp(server, "get_causal_claim", {"claim_id": "cl_missing"})


def test_review_is_appended_through_api_and_mcp(tmp_path) -> None:
    """Reviews run in their own data directory so the shared fixture's claim states stay untouched."""
    from twinie.memory import CausalMemory
    from test_memory import rec

    CausalMemory(tmp_path / "memory").register(rec("inv_a"))
    client = TestClient(create_app(data_dir=tmp_path))
    claim_id = _rest(client, "GET", "/api/memory/claims")["claims"][0]["claim_id"]
    assert client.post(f"/api/memory/claims/{claim_id}/reviews", json={"status": "supported", "reason": "x"}).status_code == 422
    assert client.post("/api/memory/claims/cl_nope/reviews", json={"status": "invalidated", "reason": "x"}).status_code == 404
    out = _rest(client, "POST", f"/api/memory/claims/{claim_id}/reviews", {"status": "superseded", "reason": "newer sensor data"})
    assert out["status"] == "superseded" and out["history"][-1]["reason"] == "Review: newer sensor data"
    server = create_server(tmp_path)
    out = _mcp(server, "review_causal_claim", {"claim_id": claim_id, "status": "invalidated", "reason": "bad calibration"})
    assert [h["to_status"] for h in out["history"]] == ["supported", "superseded", "invalidated"]
    assert len(out["evidence"]) == 1  # evidence is never deleted


def test_memory_failure_never_breaks_analysis_or_saving(env, monkeypatch) -> None:
    service = env["client"].app.state.service
    boom = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("disk on fire"))  # noqa: E731
    monkeypatch.setattr(service.memory, "context", boom)
    monkeypatch.setattr(service.memory, "register", boom)
    c = _chain(env["client"], env["pre"]["dataset_id"], "coolant_setpoint", "temperature", 26.1, 22.5)
    ctx = c["estimate"]["memory_context"]
    assert ctx["error"].startswith("Causal memory unavailable: RuntimeError") and ctx["claims"] == []
    assert c["estimate"]["estimate"] == env["first"]["estimate"]["estimate"]
    saved = _save(env["client"], c, "saved while memory is down")
    assert saved["integrity"] == "ok"
