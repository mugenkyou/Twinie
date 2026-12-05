"""Phase 3.5: one application service behind REST and MCP; MCP investigation tools; persistence across restart."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

from mcp.server.fastmcp.exceptions import ToolError
import pytest
from fastapi.testclient import TestClient

from twinie.engine.simulator import load_simulator_config
from twinie.integrations.mcp.server import create_server
from twinie_api.main import create_app

ROOT = Path(__file__).resolve().parents[1]
CUT = load_simulator_config(ROOT / "config" / "simulator.yaml").regime_shift_timestep
DISCOVERY = dict(algorithm="fci", ci_test="fisherz_power", max_samples=CUT, enforce_setpoint_tiers=True,
                 acknowledge_setpoint_exogeneity=True)
QUESTIONS = (("coolant_setpoint", "temperature", 26.1, 22.5),  # supported
             ("temperature", "failure", 1.0, 0.0))  # the correlation trap: must abstain
CONFIRM = dict(single_regime_confirmed=True, temporal_continuity_confirmed=True)


def _mcp(server, tool: str, args: dict) -> dict:
    return asyncio.run(server.call_tool(tool, args))[1]


def _rest(client, method: str, path: str, body: dict | None = None) -> dict:
    r = client.request(method, path, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _run_chain(call, ds_id: str) -> dict:
    """Drive one full analysis through an interface-neutral `call(step, args)`."""
    d = call("discover", {"dataset_id": ds_id, **DISCOVERY})
    m = call("model", {"dataset_id": ds_id, "report_id": d["report_id"]})
    out = {"discovery": d, "model": m, "questions": []}
    for treatment, outcome, target, baseline in QUESTIONS:
        lineage = {"dataset_id": ds_id, "report_id": d["report_id"], "model_id": m["model_id"]}
        i = call("identify", {**lineage, "treatment": treatment, "outcome": outcome})
        e = call("estimate", {**lineage, "identification_id": i["identification_id"], "target_value": target,
                              "baseline_value": baseline, **CONFIRM})
        out["questions"].append((i, e))
    return out


def _rest_call(client):
    paths = {"discover": "/api/discovery", "model": "/api/models", "identify": "/api/identifications",
             "estimate": "/api/estimates"}
    return lambda step, args: _rest(client, "POST", paths[step], args)


def _mcp_call(server):
    tools = {"discover": "discover_causal_graph", "model": "build_partial_scm",
             "identify": "identify_intervention", "estimate": "estimate_causal_effect"}
    return lambda step, args: _mcp(server, tools[step], args)


@pytest.fixture(scope="module")
def both(tmp_path_factory):
    """A REST app and an MCP server sharing one data directory, each with the same pre-shift window."""
    data_dir = tmp_path_factory.mktemp("twinie_shared")
    client = TestClient(create_app(data_dir=data_dir))
    server = create_server(data_dir)
    sim = _rest(client, "POST", "/api/datasets/simulator", {"seed": 42})
    rest_ds = _rest(client, "POST", f"/api/datasets/{sim['dataset_id']}/windows",
                    {"start": 0, "end": CUT, "label": "pre_shift"})
    msim = _mcp(server, "load_telemetry", {"source": "simulator", "seed": 42})
    mcp_ds = _mcp(server, "create_window", {"dataset_id": msim["dataset_id"], "start": 0, "end": CUT,
                                            "label": "pre_shift"})
    rest = _run_chain(_rest_call(client), rest_ds["dataset_id"])
    mcp = _run_chain(_mcp_call(server), mcp_ds["dataset_id"])
    return dict(data_dir=data_dir, client=client, server=server, rest_ds=rest_ds, mcp_ds=mcp_ds, rest=rest, mcp=mcp,
                mcp_parent=msim)


@pytest.mark.parametrize("text, message", [("temperature,failure\n", "no rows"),
                                           ("temperature,failure\nhot,1\n", "non-numeric")])
def test_csv_path_and_upload_reject_the_same_invalid_files(tmp_path, text, message) -> None:
    from twinie.application.service import ServiceError, TwinieService

    svc = TwinieService(tmp_path)
    path = tmp_path / "bad.csv"
    path.write_text(text, encoding="utf-8")
    for load in (lambda: svc.load_csv_path(str(path)),  # MCP
                 lambda: svc.load_csv_bytes("bad.csv", text.encode(), 2**20)):  # REST upload
        with pytest.raises(ServiceError, match=message):
            load()
    assert svc.list_datasets() == []


def test_rest_and_mcp_return_identical_scientific_results(both) -> None:
    rest, mcp = both["rest"], both["mcp"]
    assert both["rest_ds"]["dataset_fingerprint"] == both["mcp_ds"]["dataset_fingerprint"]
    assert rest["discovery"]["config"] == mcp["discovery"]["config"]
    assert rest["discovery"]["report"] == mcp["discovery"]["report"]  # edges, marks, assumptions, limitations
    assert rest["model"]["model_id"] == mcp["model"]["model_id"]
    assert rest["model"]["scm"] == mcp["model"]["scm"]
    for (ri, re_), (mi, me) in zip(rest["questions"], mcp["questions"]):
        assert ri["identification"] == mi["identification"]  # status, adjustment set, reasoning
        assert re_["estimate"] == me["estimate"]  # effect, CI, assumptions, abstention reason
        assert re_["known_caveats"] == me["known_caveats"]
    (_, supported), (trap_i, trap) = rest["questions"]
    assert supported["estimate"]["status"] == "ESTIMATED"
    assert supported["estimate"]["ci_lower"] <= supported["estimate"]["estimated_effect"] <= supported["estimate"]["ci_upper"]
    assert trap_i["identification"]["status"] != "IDENTIFIED"
    assert trap["estimate"]["status"] != "ESTIMATED" and trap["estimate"]["estimated_effect"] is None
    assert trap["estimate"]["reasoning"]  # every abstention carries a reason


def test_mcp_refuses_setpoint_tiers_without_acknowledgement(both) -> None:
    with pytest.raises(ToolError, match="acknowledge_setpoint_exogeneity"):
        _mcp(both["server"], "discover_causal_graph", {"dataset_id": both["mcp_ds"]["dataset_id"],
                                                       "enforce_setpoint_tiers": True})
    r = both["client"].post("/api/discovery", json={"dataset_id": both["rest_ds"]["dataset_id"],
                                                    "enforce_setpoint_tiers": True})
    assert r.status_code == 422  # REST rejects at the schema; the service enforces it too


def test_mcp_routing_never_assumes_exogeneity_unconfirmed(both) -> None:
    ds = both["mcp_ds"]["dataset_id"]
    _mcp(both["server"], "assess_data_quality", {"dataset_id": ds})
    decision = _mcp(both["server"], "recommend_discovery_config", {"dataset_id": ds})
    assert decision["selected"]["enforce_setpoint_tiers"] is False and decision["adaptive"] is True
    _rest(both["client"], "POST", f"/api/datasets/{both['rest_ds']['dataset_id']}/quality")
    rest = _rest(both["client"], "POST", "/api/routing/discovery", {"dataset_id": both["rest_ds"]["dataset_id"]})
    volatile = ("decision_id", "created_at", "dataset_id", "integrity_sha256", "inputs", "memory")
    assert {k: v for k, v in rest.items() if k not in volatile} == {k: v for k, v in decision.items() if k not in volatile}


def test_mcp_describe_dataset_has_stats_but_no_rows(both) -> None:
    out = _mcp(both["server"], "describe_dataset", {"dataset_id": both["mcp_ds"]["dataset_id"]})
    assert out["row_count"] == CUT and out["window"] == {"start": 0, "end": CUT} and out["synthetic"] is True
    assert set(out["summary"]["temperature"]) == {"count", "missing", "mean", "std", "min", "max"}
    assert "rows" not in out and "data" not in out
    rest = _rest(both["client"], "GET", f"/api/datasets/{both['rest_ds']['dataset_id']}/summary")
    assert rest["summary"] == out["summary"]
    listed = _mcp(both["server"], "list_datasets", {})["datasets"]
    assert {d["dataset_id"] for d in listed} >= {both["mcp_ds"]["dataset_id"]}


def _save(call, ds_id: str, chain: dict, title: str) -> dict:
    i, e = chain["questions"][0]
    return call({"title": title, "dataset_id": ds_id, "report_id": chain["discovery"]["report_id"],
                 "model_id": chain["model"]["model_id"], "identification_id": i["identification_id"],
                 "estimate_id": e["estimate_id"]})


def test_investigations_are_shared_compared_and_write_once(both) -> None:
    server, client, data_dir = both["server"], both["client"], both["data_dir"]
    spec = server.service.context.attach_specification(both["mcp_parent"]["dataset_id"], {
        "name": "Line A Pump 7", "variables": [{"id": "temperature", "description": "Pump temperature"}],
    })
    via_mcp = _save(lambda a: _mcp(server, "save_investigation", a), both["mcp_ds"]["dataset_id"], both["mcp"], "mcp")
    via_rest = _save(lambda a: _rest(client, "POST", "/api/investigations", a), both["rest_ds"]["dataset_id"],
                     both["rest"], "rest")
    assert via_mcp["integrity"] == via_rest["integrity"] == "ok"
    assert via_mcp["model_id"] == via_rest["model_id"]
    path = data_dir / "investigations" / f"{via_mcp['investigation_id']}.json"
    before = hashlib.sha256(path.read_bytes()).hexdigest()

    got = _mcp(server, "get_investigation", {"investigation_id": via_mcp["investigation_id"]})
    assert got["estimate"]["estimate"] == both["mcp"]["questions"][0][1]["estimate"]
    listed = _mcp(server, "list_investigations", {})["investigations"]
    assert via_mcp["investigation_id"] in {r["investigation_id"] for r in listed}
    assert via_mcp["dataset_spec_id"] == spec["spec_id"]
    query = f"PUMP 7 pre_shift machine_load {via_mcp['created_at'][:10]} {via_mcp['investigation_id']}"
    rest_history = client.get("/api/investigations", params={"q": query})
    assert rest_history.status_code == 200
    (match,) = rest_history.json()
    assert match["process_context"] == "Line A Pump 7" and match["evidence_class"] == "SIMULATOR_ONLY"
    assert match["dataset_label"] == "pre_shift" and match["parent_dataset_label"]
    assert _mcp(server, "list_investigations", {"q": query})["investigations"] == [match]
    assert client.get("/api/investigations", params={"q": "missing_thing"}).json() == []
    assert client.get("/api/investigations", params={"q": "x" * 201}).status_code == 422
    with pytest.raises(ToolError, match="200 characters"):
        _mcp(server, "list_investigations", {"q": "x" * 201})
    cmp = _mcp(server, "compare_investigations", {"investigation_a": via_mcp["investigation_id"],
                                                  "investigation_b": via_rest["investigation_id"]})
    assert cmp["same_question"] and cmp["same_data"] and cmp["same_model"]
    assert cmp["config_differences"] == {} and cmp["edges_only_in_a"] == cmp["edges_only_in_b"] == []
    assert cmp["estimates"][0] == cmp["estimates"][1]
    assert any("no statistical test" in n for n in cmp["notes"])
    rest_cmp = _rest(client, "POST", "/api/investigations/compare",
                     {"investigation_a": via_mcp["investigation_id"], "investigation_b": via_rest["investigation_id"]})
    assert rest_cmp == cmp

    res = asyncio.run(server.read_resource(f"twinie://investigations/{via_mcp['investigation_id']}"))
    assert json.loads(res[0].content)["investigation_id"] == via_mcp["investigation_id"]
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before  # reads never rewrite the record
    legacy = json.loads(path.read_text(encoding="utf-8"))
    for key in ("dataset_label", "parent_dataset_label", "process_context", "dataset_spec_id", "evidence_class", "integrity_sha256"):
        legacy.pop(key, None)
    legacy["estimate"]["estimate"].pop("evidence_class")
    legacy["investigation_id"] = "inv_legacy"
    legacy_path = path.with_name("inv_legacy.json")
    original = json.dumps(legacy)
    legacy_path.write_text(original, encoding="utf-8")
    (legacy_summary,) = client.get("/api/investigations", params={"q": "inv_legacy"}).json()
    assert legacy_summary["dataset_label"] == "pre_shift" and legacy_summary["integrity"] == "unverified"
    assert legacy_summary["evidence_class"] is None and legacy_summary["process_context"] is None
    legacy_report = _rest(client, "GET", "/api/investigations/inv_legacy")
    assert legacy_report["estimate"]["estimate"]["assumptions"] == got["estimate"]["estimate"]["assumptions"]
    assert legacy_path.read_text(encoding="utf-8") == original
    with pytest.raises(ToolError, match="Unknown investigation_id"):
        _mcp(server, "get_investigation", {"investigation_id": "inv_missing"})


def test_save_rejects_mixed_lineage(both) -> None:
    i, _ = both["mcp"]["questions"][0]
    with pytest.raises(ToolError, match="lineage"):
        _mcp(both["server"], "save_investigation", {
            "title": "bad", "dataset_id": both["mcp_parent"]["dataset_id"], "report_id": both["mcp"]["discovery"]["report_id"],
            "model_id": both["mcp"]["model"]["model_id"], "identification_id": i["identification_id"]})


def test_tampered_and_legacy_records_are_flagged_not_trusted(tmp_path) -> None:
    from twinie.application.investigations import InvestigationStore

    inv_dir = tmp_path / "investigations"
    store = InvestigationStore(inv_dir)
    rec = store.add({"investigation_id": "inv_aaaaaaaaaaaa", "created_at": "2026-01-01T00:00:00+00:00", "x": 1})
    assert rec["integrity"] == "ok" and rec["record_version"] == 1
    with pytest.raises(FileExistsError):
        store.add({"investigation_id": "inv_aaaaaaaaaaaa", "created_at": "2026-01-02T00:00:00+00:00", "x": 2})
    path = inv_dir / "inv_aaaaaaaaaaaa.json"
    path.write_text(path.read_text(encoding="utf-8").replace('"x": 1', '"x": 3'), encoding="utf-8")
    (inv_dir / "inv_bbbbbbbbbbbb.json").write_text(
        json.dumps({"investigation_id": "inv_bbbbbbbbbbbb", "created_at": "2025-01-01T00:00:00+00:00"}), encoding="utf-8")
    (inv_dir / "inv_cccccccccccc.json").write_text("{not json", encoding="utf-8")
    (inv_dir / "inv_dddddddddddd.json").write_text(
        '{"investigation_id":"inv_dddddddddddd","created_at":"2026-01-01","x":NaN}', encoding="utf-8")
    (inv_dir / "inv_eeeeeeeeeeee.json").write_text('{"investigation_id":"inv_eeeeeeeeeeee"}', encoding="utf-8")
    reloaded = InvestigationStore(inv_dir)
    assert reloaded.get("inv_aaaaaaaaaaaa")["integrity"] == "mismatch"
    assert reloaded.get("inv_bbbbbbbbbbbb")["integrity"] == "unverified"
    assert reloaded.get("inv_cccccccccccc") is None  # skipped and logged, others still load
    assert reloaded.get("inv_dddddddddddd") is None and reloaded.get("inv_eeeeeeeeeeee") is None
    assert len(reloaded) == 2


# ------------------------------------------------------------------ real restart (two uvicorn processes)
def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start_api(data_dir: Path) -> tuple[subprocess.Popen, str]:
    port = _free_port()
    env = {**os.environ, "TWINIE_DATA_DIR": str(data_dir),
           "PYTHONPATH": os.pathsep.join([str(ROOT / "src"), str(ROOT / "apps" / "api")])}
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "twinie_api.main:app", "--host", "127.0.0.1",
                             "--port", str(port)], cwd=ROOT, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(120):
        try:
            urllib.request.urlopen(base + "/api/health", timeout=1)
            return proc, base
        except (urllib.error.URLError, ConnectionError):
            if proc.poll() is not None:
                raise RuntimeError("API process exited during start-up")
            time.sleep(0.25)
    proc.kill()
    raise RuntimeError("API did not start")


def _http(base: str, method: str, path: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(base + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read())


def test_investigation_survives_a_real_api_restart(tmp_path) -> None:
    def chain(base):
        sim = _http(base, "POST", "/api/datasets/simulator", {"seed": 42})
        ds = _http(base, "POST", f"/api/datasets/{sim['dataset_id']}/windows", {"start": 0, "end": CUT, "label": "pre_shift"})
        call = lambda step, args: _http(base, "POST", {"discover": "/api/discovery", "model": "/api/models",  # noqa: E731
                                                       "identify": "/api/identifications", "estimate": "/api/estimates"}[step], args)
        return ds, _run_chain(call, ds["dataset_id"])

    proc, base = _start_api(tmp_path)
    try:
        ds, first = chain(base)
        saved = _save(lambda a: _http(base, "POST", "/api/investigations", a), ds["dataset_id"], first, "restart")
    finally:
        proc.terminate()
        proc.wait(timeout=30)
    path = tmp_path / "investigations" / f"{saved['investigation_id']}.json"
    before = path.read_bytes()

    proc, base = _start_api(tmp_path)
    try:
        assert _http(base, "GET", "/api/health")["datasets"] == 0  # session artifacts are in memory only
        reopened = _http(base, "GET", f"/api/investigations/{saved['investigation_id']}")
        assert reopened == saved and reopened["integrity"] == "ok"
        assert reopened["discovery"]["report"]["edges"] == first["discovery"]["report"]["edges"]
        assert reopened["estimate"]["estimate"] == first["questions"][0][1]["estimate"]
        assert reopened["setpoint_exogeneity_assumed"] is True
        # the engine is deterministic: rerunning after restart reproduces the same model id
        _, again = chain(base)
        assert again["model"]["model_id"] == saved["model_id"]
    finally:
        proc.terminate()
        proc.wait(timeout=30)
    assert path.read_bytes() == before  # reading after restart never modifies the record
