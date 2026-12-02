"""Adaptive analysis routing: pure decision rules, the evaluation, and the real chain through REST and MCP."""
from __future__ import annotations

import asyncio
from dataclasses import replace
from itertools import product
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from twinie.engine.simulator import load_simulator_config
from twinie.evaluation.routing_decisions import BASE, run_evaluation
from twinie.integrations.mcp.server import create_server
from twinie.intelligence.adaptive import CANDIDATES, decide, regime_fit
from twinie_api.main import create_app

ROOT = Path(__file__).resolve().parents[1]
CUT = load_simulator_config(ROOT / "config" / "simulator.yaml").regime_shift_timestep
VOLATILE = ("decision_id", "created_at", "dataset_id", "integrity_sha256", "integrity", "inputs", "memory",
            "acceptances", "outcomes", "accepted")


# ------------------------------------------------------------------ pure rules
def test_evaluation_adaptive_is_safe_correct_and_consistent() -> None:
    r = run_evaluation()
    a, f = r["adaptive"], r["fixed"]
    assert a["unsafe"] == 0 and a["overstated_support"] == 0 and a["false_abstentions"] == 0
    assert a["correct"] == a["scenarios"] and a["consistent"] == a["scenarios"]
    assert a["correct_abstentions"] == a["should_abstain"]
    assert f["unsafe"] >= 1  # the fixed router recommends on data spanning a detected regime change


def test_never_enables_unconfirmed_assumptions_or_risky_configs() -> None:
    risky = {c.key for c in CANDIDATES if c.risk}
    for quality, synthetic, confirmed, verdict, rows in product(
            (None, "PASS", "WARNING", "FAIL"), (True, False), (True, False),
            ("single_regime", "unknown", "straddles_change"), (30, 1000, 5000)):
        d = decide(replace(BASE, data_quality_status=quality, synthetic=synthetic, setpoints_exogenous_confirmed=confirmed,
                           regime={"verdict": verdict, "reason": "x"}, n_rows=rows, complete_rows=rows,
                           failure_counts=(rows // 2, rows - rows // 2)))
        if d["selected"]:
            assert confirmed or not d["selected"]["enforce_setpoint_tiers"]
            assert d["selected_candidate"] not in risky
            assert quality in ("PASS", "WARNING") and verdict != "straddles_change"
        if d["sufficiently_supported"]:
            assert synthetic and rows >= 5000 and verdict == "single_regime"
        # every candidate that was considered carries reasons when rejected
        assert all(c["reasons"] for c in d["candidates"] if not c["eligible"])


def test_memory_is_context_only() -> None:
    memory = {"claims": [{"claim_id": "cl_1", "treatment": "a", "outcome": "b", "status": "contested", "evidence": 2,
                          "configurations_used": ["pc/fisherz"], "different_regime_evidence": 1, "caveats": []}],
              "contradictions": [], "error": None}
    with_mem, without = decide(BASE, memory), decide(BASE)
    assert {k: v for k, v in with_mem.items() if k not in ("warnings", "memory")} == \
           {k: v for k, v in without.items() if k not in ("warnings", "memory")}
    assert any("contested" in w for w in with_mem["warnings"])


def test_regime_fit() -> None:
    parent = {"report": {"status": "CHANGE_DETECTED", "affected_variables": ["temperature"]},
              "reference_window": {"start": 0, "end": 5000}, "current_window": {"start": 5000, "end": 10000}}
    assert regime_fit({"window": {"start": 0, "end": 5000}}, None, parent)["verdict"] == "single_regime"
    assert regime_fit({"window": {"start": 4000, "end": 6000}}, None, parent)["verdict"] == "straddles_change"
    assert regime_fit({"window": None}, parent, None)["verdict"] == "straddles_change"
    assert regime_fit({"window": None}, None, None)["verdict"] == "unknown"
    stable = {**parent, "report": {"status": "STABLE"}}
    assert regime_fit({"window": None}, stable, None)["verdict"] == "single_regime"


# ------------------------------------------------------------------ real chain
def _ok(r):
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    data_dir = tmp_path_factory.mktemp("twinie_routing")
    client = TestClient(create_app(data_dir=data_dir))
    sim = _ok(client.post("/api/datasets/simulator", json={"seed": 42}))
    pre = _ok(client.post(f"/api/datasets/{sim['dataset_id']}/windows", json={"start": 0, "end": CUT, "label": "pre_shift"}))
    return dict(data_dir=data_dir, client=client, sim=sim, pre=pre)


def test_gates_then_recommendation_on_real_data(env) -> None:
    c, sim, pre = env["client"], env["sim"], env["pre"]
    route = lambda ds, **kw: _ok(c.post("/api/routing/discovery", json={"dataset_id": ds, **kw}))  # noqa: E731
    assert route(pre["dataset_id"])["status"] == "needs_input"  # quality not assessed

    for ds in (sim, pre):
        _ok(c.post(f"/api/datasets/{ds['dataset_id']}/quality", json={}))
    d = route(pre["dataset_id"], setpoints_exogenous_confirmed=True)
    assert d["selected_candidate"] == "fci_power_tiers" and not d["sufficiently_supported"]
    assert "regime not verified" in d["support_reasons"] and d["missing_inputs"]

    _ok(c.post(f"/api/datasets/{sim['dataset_id']}/regime", json={
        "reference_start": 0, "reference_end": CUT, "current_start": CUT, "current_end": sim["row_count"]}))
    full = route(sim["dataset_id"], setpoints_exogenous_confirmed=True)
    assert full["status"] == "abstained" and full["selected"] is None  # spans the detected shift

    plain = route(pre["dataset_id"])
    assert plain["selected_candidate"] == "fci_kci" and plain["sufficiently_supported"] is True
    assert plain["selected"]["enforce_setpoint_tiers"] is False and plain["assumptions_to_confirm"]
    confirmed = route(pre["dataset_id"], setpoints_exogenous_confirmed=True, treatment="machine_load_setpoint",
                      outcome="temperature")
    assert confirmed["selected"]["ci_test"] == "fisherz_power" and confirmed["selected"]["max_samples"] == CUT
    assert confirmed["sufficiently_supported"] is True and confirmed["fixed_router_selected"] == confirmed["selected"]
    assert any("under-covered" in lim for lim in confirmed["limitations"])  # known caveat for this treatment
    assert {r["config"] for r in confirmed["rejected"]} >= {"pc / fisherz", "fci / kci, 400 rows, setpoint tiers"}
    assert c.post("/api/routing/discovery", json={"dataset_id": pre["dataset_id"], "treatment": "bad name"}).status_code == 422
    assert c.post("/api/routing/discovery", json={"dataset_id": pre["dataset_id"], "treatment": "internal_stress"}).status_code == 400

    history = _ok(c.get("/api/routing/decisions", params={"dataset_id": pre["dataset_id"]}))
    assert [h["decision_id"] for h in history][:2] == [confirmed["decision_id"], plain["decision_id"]]
    env["confirmed"] = confirmed


def test_acceptance_is_explicit_and_outcomes_are_recorded(env) -> None:
    c, pre, d = env["client"], env["pre"], env["confirmed"]
    did = d["decision_id"]
    cfg = {k: v for k, v in d["selected"].items() if k not in ("min_failure_events", "subsampling_strategy")}
    run = {"dataset_id": pre["dataset_id"], **cfg, "acknowledge_setpoint_exogeneity": True, "routing_decision_id": did}
    assert c.post("/api/discovery", json=run).status_code == 400  # not accepted yet
    r = c.post(f"/api/routing/decisions/{did}/accept", json={})
    assert r.status_code == 400 and "acknowledge_setpoint_exogeneity" in r.json()["detail"]
    accepted = _ok(c.post(f"/api/routing/decisions/{did}/accept", json={"acknowledge_setpoint_exogeneity": True}))
    assert accepted["accepted"] and accepted["acceptances"][0]["acknowledged_setpoint_exogeneity"] is True
    # discovery keeps its own acknowledgement gate even for an accepted decision
    assert c.post("/api/discovery", json={**run, "acknowledge_setpoint_exogeneity": False}).status_code == 422

    disc = _ok(c.post("/api/discovery", json=run))
    _ok(c.post("/api/discovery", json={**run, "enforce_setpoint_tiers": False, "acknowledge_setpoint_exogeneity": False}))
    outcomes = _ok(c.get(f"/api/routing/decisions/{did}"))["outcomes"]
    assert [(o["followed"], o["discovery_status"]) for o in outcomes] == [(True, "SUCCESS"), (False, "SUCCESS")]
    assert outcomes[0]["report_id"] == disc["report_id"]

    abstained = _ok(c.get("/api/routing/decisions", params={"dataset_id": env["sim"]["dataset_id"]}))[0]
    assert c.post(f"/api/routing/decisions/{abstained['decision_id']}/accept", json={}).status_code == 400
    assert c.get("/api/routing/decisions/rd_missing").status_code == 404


def test_history_survives_restart_and_mcp_uses_the_same_implementation(env) -> None:
    client = TestClient(create_app(data_dir=env["data_dir"]))
    view = _ok(client.get(f"/api/routing/decisions/{env['confirmed']['decision_id']}"))
    assert view["accepted"] and len(view["outcomes"]) == 2 and view["integrity"] == "ok"

    server = create_server(env["data_dir"])
    call = lambda tool, args: asyncio.run(server.call_tool(tool, args))[1]  # noqa: E731
    ds = call("load_telemetry", {"source": "simulator", "seed": 42})["dataset_id"]
    win = call("create_window", {"dataset_id": ds, "start": 0, "end": CUT, "label": "pre_shift"})["dataset_id"]
    call("assess_data_quality", {"dataset_id": win})
    mcp = call("recommend_discovery_config", {"dataset_id": win})
    rest = _ok(env["client"].post("/api/routing/discovery", json={"dataset_id": env["pre"]["dataset_id"]}))
    # same rules; MCP's window has no regime check yet, so only the regime-dependent fields differ
    assert mcp["selected"] == rest["selected"] and [c["key"] for c in mcp["candidates"]] == [c["key"] for c in rest["candidates"]]
    assert mcp["support_reasons"] == ["regime not verified"]
    listed = call("list_routing_decisions", {"dataset_id": win})["decisions"]
    assert [x["decision_id"] for x in listed] == [mcp["decision_id"]]
    assert call("get_routing_decision", {"decision_id": mcp["decision_id"]})["accepted"] is False
    assert call("accept_routing_decision", {"decision_id": mcp["decision_id"]})["accepted"] is True


def test_routing_uses_memory_as_context_and_survives_memory_failure(env, monkeypatch) -> None:
    c, pre = env["client"], env["pre"]
    ds = pre["dataset_id"]
    report = _ok(c.get("/api/reports"))[0]
    model = _ok(c.post("/api/models", json={"dataset_id": ds, "report_id": report["report_id"]}))
    lineage = {"dataset_id": ds, "report_id": report["report_id"], "model_id": model["model_id"]}
    ident = _ok(c.post("/api/identifications", json={**lineage, "treatment": "coolant_setpoint", "outcome": "temperature"}))
    _ok(c.post("/api/investigations", json={**lineage, "title": "for routing memory",
                                              "identification_id": ident["identification_id"]}))
    q = {"dataset_id": ds, "setpoints_exogenous_confirmed": True, "treatment": "coolant_setpoint", "outcome": "temperature"}
    d = _ok(c.post("/api/routing/discovery", json=q))
    (claim,) = d["memory"]["claims"]
    assert claim["treatment"] == "coolant_setpoint" and claim["configurations_used"] == ["fci/fisherz_power + tiers"]
    assert d["memory"]["error"] is None and "never change" in d["memory"]["note"]

    boom = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("disk on fire"))  # noqa: E731
    monkeypatch.setattr(c.app.state.service.memory, "search", boom)
    broken = _ok(c.post("/api/routing/discovery", json=q))
    assert broken["memory"]["error"].startswith("RuntimeError") and broken["selected"] == d["selected"]
    assert {k: v for k, v in broken.items() if k not in VOLATILE + ("warnings",)} == \
           {k: v for k, v in d.items() if k not in VOLATILE + ("warnings",)}


def test_routing_evaluation_script_runs_on_a_cp1252_console() -> None:
    """Regression: the table's check marks crashed `python scripts/evaluate_routing.py` on Windows consoles."""
    import os
    from pathlib import Path
    import subprocess
    import sys

    root = Path(__file__).resolve().parents[1]
    env = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONPATH": str(root / "src")}
    r = subprocess.run([sys.executable, str(root / "scripts" / "evaluate_routing.py")], env=env, capture_output=True)
    assert r.returncode == 0, r.stderr.decode(errors="replace")
    assert "Correct decisions" in r.stdout.decode("utf-8")
