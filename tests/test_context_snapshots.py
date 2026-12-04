"""Graph snapshots (append-only) and snapshot comparison semantics."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from twinie.application.investigations import InvestigationStore
from twinie.application.service import ServiceError, TwinieService
from twinie.context.snapshots import compare_snapshots
from twinie_api.main import create_app
from test_context_spec import spec

FAST = dict(algorithm="fci", ci_test="fisherz_power", max_samples=500)


def snap(edges, *, cfg=None, variables=None, status="SUCCESS", fp="f1", sid="snap_a", stability=None):
    return {"snapshot_id": sid, "status": status, "dataset_fingerprint": fp, "stability": stability,
            "discovery_config": cfg or {"ci_test": "fisherz", "enforce_setpoint_tiers": False},
            "variables": variables or ["coolant_setpoint", "coolant_flow", "temperature", "vibration"],
            "edges": [{"source": a, "source_endpoint": ma, "target": b, "target_endpoint": mb} for a, ma, b, mb in edges]}


BASE = [("coolant_setpoint", "TAIL", "coolant_flow", "ARROW"), ("coolant_flow", "CIRCLE", "temperature", "CIRCLE"),
        ("temperature", "TAIL", "vibration", "ARROW")]


def by_pair(result):
    return {tuple(c["variables"]): c for c in result["changes"]}


def test_every_difference_category_is_reported_separately():
    other = [("coolant_setpoint", "TAIL", "coolant_flow", "ARROW"),  # unchanged
             ("temperature", "ARROW", "coolant_flow", "TAIL"),  # was o-o: refined and reoriented, order-independent
             ("coolant_setpoint", "CIRCLE", "vibration", "ARROW")]  # added; temperature->vibration removed
    r = compare_snapshots(snap(BASE, sid="a"), snap(other, sid="b", fp="f2"))
    c = by_pair(r)
    assert r["status"] == "LIKE_FOR_LIKE"
    assert c[("coolant_flow", "coolant_setpoint")]["change"] == "unchanged"
    assert c[("coolant_flow", "temperature")]["change"] == "mark_changed"
    assert c[("coolant_flow", "temperature")]["resolution"] == "refined"
    assert c[("coolant_setpoint", "vibration")]["change"] == "added"
    assert c[("temperature", "vibration")]["change"] == "removed"
    assert r["counts"] == {"unchanged": 1, "added": 1, "removed": 1, "mark_changed": 1, "not_comparable": 0}
    assert "not proof that a physical mechanism changed" in r["interpretation"]


def test_unresolved_endpoints_are_flagged_uncertain_even_when_unchanged():
    r = compare_snapshots(snap(BASE), snap(BASE, sid="b"))
    c = by_pair(r)
    assert c[("coolant_flow", "temperature")]["change"] == "unchanged" and c[("coolant_flow", "temperature")]["uncertain"]
    assert not c[("coolant_flow", "coolant_setpoint")]["uncertain"] and r["unresolved_edges"] == 1


def test_configuration_changes_are_named_as_a_possible_cause():
    cfg2 = {"ci_test": "fisherz", "enforce_setpoint_tiers": True}
    other = [("coolant_setpoint", "TAIL", "coolant_flow", "ARROW")]
    r = compare_snapshots(snap(BASE), snap(other, cfg=cfg2, sid="b"))
    assert r["status"] == "CONFIGURATION_OR_VARIABLES_DIFFER" and r["config_differences"] == {"enforce_setpoint_tiers": [False, True]}
    removed = by_pair(r)[("temperature", "vibration")]["possible_explanations"]
    assert removed == ["configuration differs"]
    other2 = [("coolant_setpoint", "ARROW", "coolant_flow", "TAIL")]  # flips a setpoint edge
    why = by_pair(compare_snapshots(snap(BASE), snap(other2, cfg=cfg2, sid="b")))[("coolant_flow", "coolant_setpoint")]["possible_explanations"]
    assert any("orients setpoint edges by assumption" in w for w in why)


def test_same_data_missing_stability_and_variable_gaps_are_called_out():
    r = compare_snapshots(snap(BASE), snap(BASE[:1], sid="b", variables=["coolant_setpoint", "coolant_flow", "temperature"]))
    notes = " ".join(r["notes"])
    assert "same data" in notes and "sampling variation is unmeasured" in notes and "variable sets differ" in notes
    assert by_pair(r)[("temperature", "vibration")]["change"] == "not_comparable"  # vibration absent on one side


def test_failed_discovery_cannot_be_compared():
    r = compare_snapshots(snap(BASE), snap([], status="INSUFFICIENT_DATA", sid="b"))
    assert r["status"] == "NOT_COMPARABLE" and "INSUFFICIENT_DATA" in r["reasons"][0] and r["changes"] == []


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    s = TwinieService(tmp_path_factory.mktemp("snap"))
    ds = s.load_simulator(sample_count=1200, seed=5)["dataset_id"]
    s.context.attach_specification(ds, spec(background=[{"kind": "exogenous", "variables": ["coolant_setpoint"], "source": "design", "confirmed_by": "A. Rao"}]))
    w1, w2 = (s.create_window(ds, a, b, f"rows {a}-{b}")["dataset_id"] for a, b in ((0, 600), (600, 1200)))
    reps = {k: s.discover(w, FAST)["report_id"] for k, w in (("w1", w1), ("w2", w2))}
    return s, ds, w1, w2, reps


def test_snapshot_records_the_context_it_needs(world):
    s, ds, w1, w2, reps = world
    a = s.context.create_snapshot(w1, reps["w1"], "before")
    assert a["dataset_fingerprint"] != a["lineage_fingerprint"]  # window data vs the parent it came from
    assert a["spec_version"] == 1 and a["algorithm"]["name"] and a["algorithm"]["causal_learn"]
    assert a["regime"]["window"] == {"start": 0, "end": 600} and a["discovery_config"]["ci_test"] == "fisherz_power"
    assert a["stability"] is None and a["background"]["declared"][0]["confirmed_by"] == "A. Rao"
    assert all("orientation_basis" in e["provenance"] for e in a["edges"]) and a["integrity"] == "ok"


def test_before_after_comparison_end_to_end(world):
    s, ds, w1, w2, reps = world
    a, b = s.context.create_snapshot(w1, reps["w1"]), s.context.create_snapshot(w2, reps["w2"])
    assert len(s.context.list_snapshots(ds)) >= 2  # windows are listed under their parent
    r = s.context.compare(a["snapshot_id"], b["snapshot_id"])
    assert r["status"] == "LIKE_FOR_LIKE" and sum(r["counts"].values()) == len(r["changes"])


def test_snapshot_is_immutable_and_tampering_is_detected(world, tmp_path):
    s, ds, w1, w2, reps = world
    rec = s.context.create_snapshot(w1, reps["w1"])
    with pytest.raises(FileExistsError):
        s.context.snapshots.add({**rec})  # an id can never be written twice
    path = s.context.snapshots.directory / f"{rec['snapshot_id']}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["edges"] = []
    path.write_text(json.dumps(data), encoding="utf-8")
    assert InvestigationStore(path.parent, "snap", "snapshot_id").get(rec["snapshot_id"])["integrity"] == "mismatch"


def test_lineage_is_enforced(world):
    s, ds, w1, w2, reps = world
    with pytest.raises(ServiceError, match="another dataset"):
        s.context.create_snapshot(w1, reps["w2"])
    with pytest.raises(ServiceError, match="Unknown snapshot_id"):
        s.context.compare("snap_nope", "snap_nope")


def test_rest_round_trip(tmp_path):
    c = TestClient(create_app(data_dir=tmp_path))
    ds = c.post("/api/datasets/simulator", json={"sample_count": 800, "seed": 5}).json()["dataset_id"]
    rep = c.post("/api/discovery", json={"dataset_id": ds, **FAST}).json()["report_id"]
    a = c.post(f"/api/datasets/{ds}/snapshots", json={"report_id": rep, "label": "one"})
    assert a.status_code == 200
    b = c.post(f"/api/datasets/{ds}/snapshots", json={"report_id": rep, "label": "two"}).json()
    r = c.post("/api/snapshots/compare", json={"baseline_id": a.json()["snapshot_id"], "other_id": b["snapshot_id"]}).json()
    assert r["counts"]["added"] == r["counts"]["removed"] == r["counts"]["mark_changed"] == 0
    assert any("same data" in n for n in r["notes"])
    assert c.get(f"/api/snapshots/{b['snapshot_id']}").json()["label"] == "two"
    assert len(c.get(f"/api/datasets/{ds}/snapshots").json()) == 2
    assert c.get("/api/snapshots/snap_missing").status_code == 404


def test_stability_is_a_separate_record_joined_on_read(world, tmp_path):
    s, ds, w1, w2, reps = world
    snap = s.context.create_snapshot(w1, reps["w1"], "to stabilise")
    assert s.context.get_snapshot(snap["snapshot_id"])["stability"] is None
    st = s.context.compute_stability(snap["snapshot_id"], [1, 2, 3])
    assert st["n_runs"] == 3 and st["seeds"] == [1, 2, 3] and "not causal probabilities" in st["note"]
    got = s.context.get_snapshot(snap["snapshot_id"])
    assert got["stability"]["stability_id"] == st["stability_id"] and got["integrity"] == "ok"  # snapshot file untouched
    assert s.context.snapshots.get(snap["snapshot_id"])["stability"] is None
    assert [x for x in s.context.list_snapshots(w1) if x["snapshot_id"] == snap["snapshot_id"]][0]["has_stability"]
    other = s.context.create_snapshot(w2, reps["w2"])
    r = s.context.compare(snap["snapshot_id"], other["snapshot_id"])
    assert any("sampling variation is unmeasured" in n for n in r["notes"])  # only one side has stability
    s.context.compute_stability(other["snapshot_id"], [1, 2])
    r = s.context.compare(snap["snapshot_id"], other["snapshot_id"])
    assert any("empirical, not a causal probability" in n for n in r["notes"])


def test_unstable_changed_edges_are_flagged_with_their_recurrence():
    a = snap([("a", "TAIL", "b", "ARROW")], variables=["a", "b"], stability={"n_runs": 5, "edges": [{"pair": ["a", "b"], "adjacency_frequency": 0.4}]})
    b = snap([], variables=["a", "b"], sid="b", stability={"n_runs": 5, "edges": []})
    why = by_pair(compare_snapshots(a, b))[("a", "b")]["possible_explanations"]
    assert why == ["baseline: this adjacency recurs in only 40% of 5 resampled runs"]


def test_stability_input_and_session_checks(world, tmp_path):
    s, ds, w1, w2, reps = world
    snap = s.context.create_snapshot(w1, reps["w1"])
    for bad in ([1], [1, 1], [1, -2], list(range(11))):
        with pytest.raises(ServiceError, match="seeds must be"):
            s.context.compute_stability(snap["snapshot_id"], bad)
    fresh = TwinieService(s.context.snapshots.directory.parent)  # same records, but the dataset is not loaded here
    with pytest.raises(ServiceError, match="not loaded in this session"):
        fresh.context.compute_stability(snap["snapshot_id"], [1, 2])


def test_stability_rest(tmp_path):
    c = TestClient(create_app(data_dir=tmp_path))
    ds = c.post("/api/datasets/simulator", json={"sample_count": 800, "seed": 5}).json()["dataset_id"]
    rep = c.post("/api/discovery", json={"dataset_id": ds, **FAST}).json()["report_id"]
    sid = c.post(f"/api/datasets/{ds}/snapshots", json={"report_id": rep}).json()["snapshot_id"]
    r = c.post(f"/api/snapshots/{sid}/stability", json={"seeds": [7, 8]})
    assert r.status_code == 200 and r.json()["n_runs"] == 2
    assert c.get(f"/api/snapshots/{sid}").json()["stability"]["seeds"] == [7, 8]
    assert c.post(f"/api/snapshots/{sid}/stability", json={"seeds": [1]}).status_code == 422
    assert c.post("/api/snapshots/snap_none/stability", json={}).status_code == 404
