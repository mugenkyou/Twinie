"""Execution model: real stage timings, ordered events, the dependency graph, fingerprints, background runs and SSE."""
from __future__ import annotations

from datetime import datetime
import time

from fastapi.testclient import TestClient
import pytest

from twinie.application.execution import (DEPENDENCIES, STAGE_ORDER, ExecutionRecorder, canonical_json,
                                          configuration_fingerprint)
from twinie_api.main import create_app

CUT = 5000
Q = {"treatment": "coolant_setpoint", "outcome": "temperature"}
CONFIRM = {"single_regime_confirmed": True, "temporal_continuity_confirmed": True}


def _rest(client, method, path, body=None, status=200):
    r = client.request(method, path, json=body)
    assert r.status_code == status, r.text
    return r.json()


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    app = create_app(data_dir=tmp_path_factory.mktemp("twinie_exec"))
    client = TestClient(app)
    sim = _rest(client, "POST", "/api/datasets/simulator", {"seed": 42})
    _rest(client, "POST", f"/api/datasets/{sim['dataset_id']}/regime",
          {"reference_start": 0, "reference_end": CUT, "current_start": CUT, "current_end": 2 * CUT})
    pre = _rest(client, "POST", f"/api/datasets/{sim['dataset_id']}/windows", {"start": 0, "end": CUT, "label": "pre"})
    ask = _rest(client, "POST", "/api/investigate", {"dataset_id": pre["dataset_id"], **Q, "setpoints_exogenous_confirmed": True})
    did = ask["routing"]["decision_id"]
    _rest(client, "POST", f"/api/routing/decisions/{did}/accept", {"acknowledge_setpoint_exogeneity": True})
    done = _rest(client, "POST", "/api/investigate", {"dataset_id": pre["dataset_id"], **Q, "routing_decision_id": did, **CONFIRM})
    return dict(client=client, svc=app.state.service, pre=pre, ask=ask, done=done, did=did, sim=sim)


def _ts(x):
    return datetime.fromisoformat(x)


def test_every_run_carries_a_complete_execution_record(env) -> None:
    ex = env["done"]["execution"]
    assert ex["run_id"] == env["done"]["run_id"] and ex["execution_version"] == "execution_v1"
    assert ex["overall_status"] == "COMPLETED"
    assert [s["stage_name"] for s in ex["stages"]] == list(STAGE_ORDER)
    assert ex["dataset_fingerprint"] == env["pre"]["dataset_fingerprint"] and len(ex["dataset_fingerprint"]) == 64
    assert ex["duration_ms"] > 0 and _ts(ex["finished_at"]) >= _ts(ex["started_at"])
    for s in ex["stages"]:
        assert s["status"] == "COMPLETED", s
        assert s["duration_ms"] is not None and s["duration_ms"] >= 0
        assert _ts(s["finished_at"]) >= _ts(s["started_at"])
        assert s["dependencies"] == list(DEPENDENCIES[s["stage_name"]])
    # a stage that depends on another starts only after that one finished
    by = {s["stage_name"]: s for s in ex["stages"]}
    for name, deps in DEPENDENCIES.items():
        for d in deps:
            assert _ts(by[d]["finished_at"]) <= _ts(by[name]["started_at"]), (d, name)
    assert by["discovery"]["duration_ms"] > by["quality"]["duration_ms"]  # discovery really is the expensive stage
    # routing stage carries real backend NeuroRoute candidate counts and evaluation details
    routing_out = by["routing"]["output_reference"]
    assert routing_out["candidates_evaluated"] == len(env["done"]["routing"]["candidates"])
    assert len(routing_out["candidates"]) == routing_out["candidates_evaluated"]
    assert routing_out["selected_candidate"] == env["done"]["routing"]["selected_candidate"]


def test_events_are_ordered_numbered_and_match_the_stages(env) -> None:
    ex = env["done"]["execution"]
    ev = ex["events"]
    assert [e["sequence"] for e in ev] == list(range(1, len(ev) + 1))
    assert all(e["run_id"] == ex["run_id"] for e in ev)
    assert ev[0]["type"] == "RUN_CREATED" and ev[-1]["type"] == "RUN_COMPLETED"
    times = [_ts(e["timestamp"]) for e in ev]
    assert times == sorted(times)
    for name in STAGE_ORDER:
        types = [e["type"] for e in ev if e["stage_id"] == f"{ex['run_id']}:{name}"]
        assert types.index("STAGE_STARTED") < max(i for i, t in enumerate(types) if t.startswith("STAGE_") and t != "STAGE_STARTED")
    kinds = {e["type"] for e in ev}
    assert {"ROUTING_DECISION_ACCEPTED", "ASSUMPTION_ACKNOWLEDGED", "WARNING_RAISED"} <= kinds
    ack = next(e for e in ev if e["type"] == "ASSUMPTION_ACKNOWLEDGED")
    assert ack["payload"]["decision_id"] == env["did"] and ack["payload"]["applies_to"]["enforce_setpoint_tiers"] is True
    assert "no authentication" in ack["payload"]["identity"]


def test_awaiting_input_is_not_an_abstention_or_failure_and_skipped_is_not_failed(env) -> None:
    ex = env["ask"]["execution"]
    st = {s["stage_name"]: s["status"] for s in ex["stages"]}
    assert ex["overall_status"] == "AWAITING_INPUT" and st["routing"] == "AWAITING_INPUT"
    assert st["discovery"] == "SKIPPED" and st["estimation"] == "SKIPPED"
    assert ex["failures"] == [] and ex["abstentions"] == []
    skipped = next(s for s in ex["stages"] if s["stage_name"] == "discovery")
    assert skipped["duration_ms"] is None and skipped["skip_reason"] and skipped["started_at"] is None
    assert any(e["type"] == "ROUTING_DECISION_CREATED" for e in ex["events"])


def test_unidentified_effect_abstains_and_estimation_is_skipped_not_failed(env) -> None:
    run = _rest(env["client"], "POST", "/api/investigate",
                {"dataset_id": env["pre"]["dataset_id"], "treatment": "temperature", "outcome": "failure",
                 "routing_decision_id": env["did"], **CONFIRM})
    st = {s["stage_name"]: s["status"] for s in run["execution"]["stages"]}
    assert st["identification"] == "ABSTAINED" and st["estimation"] == "SKIPPED"
    assert run["execution"]["overall_status"] == "ABSTAINED" and run["execution"]["failures"] == []


def test_fingerprints_are_deterministic_and_sensitive(env) -> None:
    a = configuration_fingerprint({"b": 1, "a": [1, 2], "c": {"y": 1.5, "x": None}})
    b = configuration_fingerprint({"c": {"x": None, "y": 1.5}, "a": [1, 2], "b": 1})
    assert a == b and len(a[0]) == 64
    assert configuration_fingerprint({"a": 1})[0] != configuration_fingerprint({"a": 2})[0]
    with pytest.raises(ValueError):
        canonical_json({"a": float("nan")})
    # the same accepted configuration and question give the same fingerprint; a different question does not
    again = _rest(env["client"], "POST", "/api/investigate",
                  {"dataset_id": env["pre"]["dataset_id"], **Q, "routing_decision_id": env["did"], **CONFIRM})
    assert again["execution"]["configuration_fingerprint"] == env["done"]["execution"]["configuration_fingerprint"]
    other = _rest(env["client"], "POST", "/api/investigate",
                  {"dataset_id": env["pre"]["dataset_id"], "treatment": "temperature", "outcome": "failure",
                   "routing_decision_id": env["did"], **CONFIRM})
    assert other["execution"]["configuration_fingerprint"] != env["done"]["execution"]["configuration_fingerprint"]
    assert env["done"]["execution"]["canonical_configuration"]["acknowledged_setpoint_exogeneity"] is True


def test_recorder_rejects_late_changes_to_a_closed_stage() -> None:
    r = ExecutionRecorder(None, "ds_x", "a", "b", None, workflow_version="t")
    r.end("dataset", "ok", "done")
    r.end("dataset", "failed", "too late")
    assert r.snapshot()["stages"][0]["status"] == "COMPLETED" and r.snapshot()["failures"] == []


def test_background_run_streams_real_events_and_survives_reconnection(env) -> None:
    c = env["client"]
    start = _rest(c, "POST", "/api/executions/start", {"dataset_id": env["pre"]["dataset_id"], **Q, "routing_decision_id": env["did"], **CONFIRM})
    run_id = start["run_id"]
    assert run_id.startswith("run_")
    seen: list[dict] = []
    deadline = time.time() + 240
    after = 0
    while time.time() < deadline:  # poll like a reconnecting client: only events after the last one it has
        got = _rest(c, "GET", f"/api/executions/{run_id}/events?after={after}")
        seen += got
        after = seen[-1]["sequence"] if seen else 0
        if seen and seen[-1]["type"] == "RUN_COMPLETED":
            break
        time.sleep(0.3)
    assert [e["sequence"] for e in seen] == list(range(1, len(seen) + 1))  # no gaps, no duplicates
    rec = _rest(c, "GET", f"/api/executions/{run_id}")
    assert rec["overall_status"] == "COMPLETED" and len(rec["events"]) == len(seen)
    # the same run is stored with its final execution, and the event stream replays from any point
    assert _rest(c, "GET", f"/api/investigate/runs/{run_id}")["execution"]["overall_status"] == "COMPLETED"
    with c.stream("GET", f"/api/executions/{run_id}/stream", headers={"Last-Event-ID": "5"}) as r:
        body = "".join(r.iter_text())
    assert "id: 6\n" in body and "id: 5\n" not in body and "event: end" in body
    assert any(x["run_id"] == run_id for x in _rest(c, "GET", "/api/executions"))


def test_bad_requests_to_the_execution_api_fail_cleanly(env) -> None:
    c = env["client"]
    _rest(c, "POST", "/api/executions/start", {"dataset_id": "ds_nope", **Q}, status=404)
    _rest(c, "POST", "/api/executions/start", {"dataset_id": env["pre"]["dataset_id"], "treatment": "x", "outcome": "temperature"}, status=400)
    _rest(c, "GET", "/api/executions/run_000000000000", status=404)
    _rest(c, "GET", "/api/executions/..%2Fsecret", status=404)
    _rest(c, "GET", "/api/executions/run_000000000000/events?after=-1", status=422)


# ---- replay laboratory and metrics ------------------------------------------------------------
def test_exact_replay_recomputes_nothing_and_reexecution_reports_real_checks(env) -> None:
    c = env["client"]
    exact = _rest(c, "POST", "/api/experiments", {"mode": "exact", "run_id": env["done"]["run_id"]})
    assert exact["recomputed"] is False and exact["integrity"] == "ok" and exact["experiment_id"].startswith("exp_")
    re = _rest(c, "POST", "/api/experiments", {"mode": "reexecute", "run_id": env["done"]["run_id"]})
    assert re["recomputed"] is True and re["discovery_recomputed"] is True and re["new_run_id"] != env["done"]["run_id"]
    assert re["checks"]["dataset_fingerprint_matches"] and re["checks"]["configuration_fingerprint_matches"]
    assert re["reproduced"] is True, re["checks"]
    assert _rest(c, "GET", f"/api/experiments/{re['experiment_id']}")["mode"] == "reexecute"
    assert {e["experiment_id"] for e in _rest(c, "GET", "/api/experiments")} >= {exact["experiment_id"], re["experiment_id"]}


def test_comparison_warns_about_different_questions_and_scores_only_synthetic_truth(env) -> None:
    c = env["client"]
    other = _rest(c, "POST", "/api/investigate", {"dataset_id": env["pre"]["dataset_id"], "treatment": "temperature",
                                                  "outcome": "failure", "routing_decision_id": env["did"], **CONFIRM})
    cmp_ = _rest(c, "POST", "/api/experiments", {"mode": "compare", "run_id": env["done"]["run_id"], "other_run_id": other["run_id"]})
    assert any("different questions" in w for w in cmp_["warnings"])
    gt = cmp_["a"]["ground_truth"]
    assert gt is not None and 0 <= gt["skeleton_precision"] <= 1 and "false_definite_ancestral_claims" in gt
    _rest(c, "POST", "/api/experiments", {"mode": "compare", "run_id": env["done"]["run_id"]}, status=400)
    _rest(c, "POST", "/api/experiments", {"mode": "reexecute", "run_id": "run_000000000000"}, status=404)


def test_uploaded_data_gets_no_ground_truth(env) -> None:
    csv = env["svc"].registry.get_dataset(env["sim"]["dataset_id"]).head(300).to_csv(index=False)
    up = env["client"].post("/api/datasets/upload", files={"file": ("x.csv", csv, "text/csv")}).json()
    assert env["svc"]._datasets[up["dataset_id"]]["synthetic"] is False
    from twinie.evaluation.replay.lab import _ground_truth
    assert _ground_truth(env["svc"], {"dataset_id": up["dataset_id"], "discovery": {"report_id": "x"}}) is None


def test_operational_metrics_withhold_percentiles_until_enough_samples(env) -> None:
    m = _rest(env["client"], "GET", "/api/metrics/operations")
    assert m["runs"] >= 3 and m["run_duration_ms"]["n"] >= 3
    assert "p95" not in m["run_duration_ms"] and "percentiles_withheld" in m["run_duration_ms"]
    assert m["stage_duration_ms"]["discovery"]["max"] >= m["stage_duration_ms"]["quality"]["min"]
    from twinie.evaluation.replay.lab import _stats
    assert {"p50", "p95"} <= set(_stats([float(i) for i in range(25)]))


def test_skip_rest_closes_memory_and_unknown_stage_raises_keyerror(env) -> None:
    from twinie.application.execution import ExecutionRecorder

    ask = _rest(env["client"], "POST", "/api/investigate", {
        "dataset_id": env["pre"]["dataset_id"], "treatment": "coolant_setpoint", "outcome": "temperature",
        "setpoints_exogenous_confirmed": True,
    })
    assert all(s["status"] != "PENDING" for s in ask["execution"]["stages"])
    mem = next(s for s in ask["execution"]["stages"] if s["stage_name"] == "memory")
    assert mem["status"] == "SKIPPED"
    rec = ExecutionRecorder(None, env["pre"]["dataset_id"], "coolant_setpoint", "temperature", None, workflow_version="test")
    with pytest.raises(KeyError):
        rec._stage("nonexistent_stage")
