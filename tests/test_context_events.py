"""Operational events: normalisation, provenance, and alignment to the telemetry row clock."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from twinie.application.service import ServiceError, TwinieService
from twinie.context.events import align_to_rows, normalize_events
from twinie_api.main import create_app
from test_context_spec import spec


def ev(ts, kind="alarm", **kw):
    return {"timestamp": ts, "kind": kind, **kw}


def test_timezones_duplicates_order_and_rejections_are_all_reported():
    raw = [ev("2026-01-01T05:31:00", "alarm", variable="temperature"),  # naive: read as Asia/Kolkata
           ev("2026-01-01T00:01:00+00:00", "alarm", variable="temperature"),  # the same instant, explicit UTC
           ev("2026-01-01T00:00:10Z", "restart"),  # earlier than its predecessor: out of order
           ev(None, "alarm"), ev("not a time", "alarm"), ev("2026-01-01T00:02:00Z", "explosion"),
           ev("2026-01-01T00:02:00Z", "alarm", variable="ghost")]
    out = normalize_events(raw, tz="Asia/Kolkata", declared_variables={"temperature"})
    assert [e["kind"] for e in out["events"]] == ["restart", "alarm"]
    assert out["events"][1]["timestamp_utc"].startswith("2026-01-01T00:01:00")
    assert len(out["duplicates"]) == 1 and out["duplicates"][0]["source_index"] == 1
    assert out["out_of_order_count"] == 1
    assert len(out["rejected"]) == 4 and {r["source_index"] for r in out["rejected"]} == {3, 4, 5, 6}
    assert any("missing timestamp" in r["reason"] for r in out["rejected"])


def test_ambiguous_dst_time_is_rejected_not_guessed():
    out = normalize_events([ev("2026-11-01T01:30:00")], tz="America/New_York")  # occurs twice that night
    assert out["events"] == [] and "timestamp" in out["rejected"][0]["reason"]


def test_alignment_rows_uncertainty_and_multiple_events():
    events = normalize_events([ev("2026-01-01T00:00:30Z"), ev("2026-01-01T00:00:45Z", "shutdown"),
                               ev("2026-01-01T00:05:00Z", "restart", precision_seconds=45),
                               ev("2025-12-31T23:00:00Z", "maintenance"), ev("2026-01-01T09:00:00Z", "alarm")],
                              tz="UTC")["events"]
    out = align_to_rows(events, start="2026-01-01T00:00:00", tz="UTC", cadence_seconds=60, clock_uncertainty=0, n_rows=100)
    rows = {p["kind"]: p for p in out["placed"]}
    assert rows["alarm"]["row"] == 0 and rows["shutdown"]["row"] == 0 and out["rows_with_multiple_events"] == [0]
    assert rows["restart"]["row"] == 5 and rows["restart"]["row_range"] == [4, 5] and rows["restart"]["ambiguous_row"]
    assert {o["kind"] for o in out["outside_dataset"]} == {"maintenance"} or len(out["outside_dataset"]) == 2
    assert "not evidence that an event caused" in out["interpretation"]


@pytest.fixture
def svc(tmp_path):
    s = TwinieService(tmp_path)
    ds = s.load_simulator(sample_count=600, seed=3)["dataset_id"]
    return s, ds


def test_service_flow_lineage_and_requirements(svc):
    s, ds = svc
    with pytest.raises(ServiceError, match="row clock"):  # events can be saved, but not placed without a declared clock
        s.context.align_events(ds, s.context.ingest_events(ds, [ev("2026-01-01T00:10:00Z")], "plant log")["event_set_id"])
    s.context.attach_specification(ds, spec())
    saved = s.context.ingest_events(ds, [ev("2026-01-01T05:40:00", "maintenance", variable="coolant_flow"),
                                         ev("2026-01-01T05:40:00", "maintenance", variable="coolant_flow")], "CMMS export")
    assert saved["spec_id"] and saved["integrity"] == "ok" and len(saved["duplicates"]) == 1
    out = s.context.align_events(ds, saved["event_set_id"])
    assert out["placed"][0]["row"] == 340 and out["duplicate_count"] == 1
    narrow = s.create_window(ds, 5, 300)["dataset_id"]  # does not reach row 340
    gone = s.context.align_events(narrow, saved["event_set_id"])
    assert gone["placed"] == [] and len(gone["outside_dataset"]) == 1
    win = s.create_window(ds, 5, 500)["dataset_id"]
    assert s.context.align_events(win, saved["event_set_id"])["placed"][0]["row"] == 335  # window-relative: 340 - 5
    other = s.load_simulator(sample_count=600, seed=4)["dataset_id"]
    with pytest.raises(ServiceError, match="different data"):
        s.context.align_events(other, saved["event_set_id"])
    assert s.context.list_event_sets(ds)[0]["event_count"] == 1


def test_bad_input_is_refused(svc):
    s, ds = svc
    with pytest.raises(ServiceError, match="source"):
        s.context.ingest_events(ds, [ev("2026-01-01T00:00:00Z")], "")
    with pytest.raises(ServiceError, match="No usable events"):
        s.context.ingest_events(ds, [ev("nonsense")], "log")
    s.context.attach_specification(ds, spec())
    with pytest.raises(ServiceError, match="not declared"):
        s.context.ingest_events(ds, [ev("2026-01-01T00:00:00Z", variable="ghost")], "log")


def test_events_do_not_touch_discovery_or_the_dataset(svc):
    s, ds = svc
    before = s.get_dataset(ds)["dataset_fingerprint"]
    s.context.attach_specification(ds, spec())
    s.context.ingest_events(ds, [ev("2026-01-01T05:40:00")], "log")
    assert s.get_dataset(ds)["dataset_fingerprint"] == before


def test_rest_round_trip(tmp_path):
    c = TestClient(create_app(data_dir=tmp_path))
    ds = c.post("/api/datasets/simulator", json={"sample_count": 600, "seed": 3}).json()["dataset_id"]
    c.post(f"/api/datasets/{ds}/specification", json=spec())
    r = c.post(f"/api/datasets/{ds}/events", json={"source": "log", "events": [ev("2026-01-01T05:31:00", "restart")]})
    assert r.status_code == 200
    eid = r.json()["event_set_id"]
    assert c.get(f"/api/events/{eid}").json()["events"][0]["kind"] == "restart"
    assert c.post(f"/api/datasets/{ds}/events/{eid}/align").json()["placed"][0]["row"] == 331
    assert len(c.get(f"/api/datasets/{ds}/events").json()) == 1
    assert c.post(f"/api/datasets/{ds}/events", json={"source": "log", "events": [ev("junk")]}).status_code == 400
    assert c.get("/api/events/evt_nope").status_code == 404


def test_event_csv_upload_rejects_oversize_without_saving_a_partial_file(tmp_path):
    csv = b"timestamp,kind\n2026-01-01T00:00:10Z,restart\n"
    c = TestClient(create_app(data_dir=tmp_path, max_upload_bytes=len(csv)))
    ds = c.post("/api/datasets/simulator", json={"sample_count": 600, "seed": 3}).json()["dataset_id"]
    path = f"/api/datasets/{ds}/events"
    params = {"source": "log"}
    too_large = c.post(f"{path}/upload", data=params, files={"file": ("events.csv", csv + b"\n", "text/csv")})
    assert too_large.status_code == 413 and c.get(path).json() == []
    accepted = c.post(f"{path}/upload", data=params, files={"file": ("events.csv", csv, "text/csv")})
    assert accepted.status_code == 200 and len(c.get(path).json()) == 1
