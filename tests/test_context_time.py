"""A CSV time column (irregular sampling respected) and event CSV upload."""
from __future__ import annotations

import io

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from twinie.application.service import ServiceError, TwinieService
from twinie.context.events import align_to_times, events_from_csv, normalize_events
from twinie_api.main import create_app
from test_context_spec import spec

N = 300


def csv_with_times(tz_naive=True, bad=None, start="2026-01-01 00:00:00") -> bytes:
    """Simulator telemetry plus a timestamp column: 60 s steps, but a 10-minute outage between rows 99 and 100."""
    s = TwinieService()
    data = s._data(s.load_simulator(sample_count=N, seed=3)["dataset_id"]).reset_index(drop=True)
    secs = [60 * i for i in range(N)]
    secs = [x + (540 if i >= 100 else 0) for i, x in enumerate(secs)]  # gap of 600 s at row 100
    ts = pd.Timestamp(start) + pd.to_timedelta(secs, unit="s")
    data.insert(0, "ts", ts.strftime("%Y-%m-%d %H:%M:%S") if tz_naive else ts.strftime("%Y-%m-%dT%H:%M:%S+00:00"))
    if bad == "dup":
        data.loc[5, "ts"] = data.loc[4, "ts"]
    if bad == "blank":
        data.loc[7, "ts"] = ""
    return data.to_csv(index=False).encode()


@pytest.fixture
def svc(tmp_path):
    s = TwinieService(tmp_path)
    ds = s.load_csv_bytes("plant.csv", csv_with_times(), 2**22, time_column="ts", timezone_name="Asia/Kolkata")["dataset_id"]
    return s, ds


def test_time_column_is_split_off_and_described(svc):
    s, ds = svc
    meta = s.get_dataset(ds)
    assert "ts" not in meta["columns"] and meta["row_count"] == N
    axis = meta["time_axis"]
    assert axis["source_column"] == "ts" and axis["timezone"] == "Asia/Kolkata" and axis["regular"] is False
    assert axis["median_cadence_seconds"] == 60.0 and axis["start"].startswith("2025-12-31T18:30")  # 00:00 IST in UTC


def test_alignment_uses_the_real_timestamps_across_the_gap(svc):
    s, ds = svc
    s.context.attach_specification(ds, spec(time={"time_column": "ts", "timezone": "Asia/Kolkata"}))
    ev = s.context.ingest_events(ds, [{"timestamp": "2026-01-01 01:30:00", "kind": "alarm"},  # inside the outage: row 99 holds on
                                      {"timestamp": "2026-01-01 01:41:00", "kind": "restart", "precision_seconds": 30},
                                      {"timestamp": "2026-01-01 23:00:00", "kind": "shutdown"}], "log")
    out = s.context.align_events(ds, ev["event_set_id"])
    rows = {p["kind"]: p for p in out["placed"]}
    assert out["time_axis"]["regular"] is False
    assert rows["alarm"]["row"] == 90  # rows are 60 s apart up to row 99 (01:39), so 01:30 is row 90
    assert rows["restart"]["row"] == 99  # 01:41 is inside the outage: the last sample at or before it is row 99
    assert rows["restart"]["row_range"] == [99, 99]  # row 100 is only at 01:50, so +-30 s does not reach it
    assert [o["kind"] for o in out["outside_dataset"]] == ["shutdown"]


def test_window_slices_the_timestamps(svc):
    s, ds = svc
    ev = s.context.ingest_events(ds, [{"timestamp": "2026-01-01 03:00:00", "kind": "alarm"}], "log")
    full = s.context.align_events(ds, ev["event_set_id"])["placed"][0]["row"]
    win = s.create_window(ds, 50, 250)["dataset_id"]
    assert s.context.align_events(win, ev["event_set_id"])["placed"][0]["row"] == full - 50


def test_bad_time_columns_are_refused():
    s = TwinieService()
    for bad in ("dup", "blank"):
        with pytest.raises(ServiceError, match="strictly increasing|cannot be read"):
            s.load_csv_bytes("p.csv", csv_with_times(bad=bad), 2**22, time_column="ts")
    with pytest.raises(ServiceError, match="not a column"):
        s.load_csv_bytes("p.csv", csv_with_times(), 2**22, time_column="nope")
    with pytest.raises(ServiceError, match="cannot be read"):
        s.load_csv_bytes("p.csv", csv_with_times(), 2**22, time_column="ts", timezone_name="Mars/Base")
    dst = pd.DataFrame({"ts": ["2026-11-01 01:30:00", "2026-11-01 02:30:00"], "temperature": [1.0, 2.0]}).to_csv(index=False).encode()
    with pytest.raises(ServiceError, match="ambiguous"):
        s.context.split_time_column(pd.read_csv(io.BytesIO(dst)), "ts", "America/New_York")


def test_spec_time_column_must_match_what_was_loaded(svc):
    s, ds = svc
    with pytest.raises(ServiceError, match="was not given"):
        s.context.attach_specification(ds, spec(time={"time_column": "other"}))
    plain = s.load_simulator(sample_count=100, seed=1)["dataset_id"]
    with pytest.raises(ServiceError, match="was not given"):
        s.context.attach_specification(plain, spec(time={"time_column": "ts"}))


def test_events_ingested_against_another_time_axis_are_not_aligned(svc):
    s, ds = svc
    ev = s.context.ingest_events(ds, [{"timestamp": "2026-01-01 01:00:00", "kind": "alarm"}], "log")
    assert ev["time_axis_digest"]
    s2 = TwinieService(s.context.events.directory.parent)
    same = s2.load_csv_bytes("plant.csv", csv_with_times(), 2**22, time_column="ts", timezone_name="Asia/Kolkata")["dataset_id"]
    assert s2.context.align_events(same, ev["event_set_id"])["placed"]  # identical data and times: found by fingerprint
    shifted = csv_with_times(start="2026-01-02 00:00:00")
    other = s2.load_csv_bytes("plant.csv", shifted, 2**22, time_column="ts", timezone_name="Asia/Kolkata")["dataset_id"]
    with pytest.raises(ServiceError, match="different time axis"):
        s2.context.align_events(other, ev["event_set_id"])


def test_event_csv_parsing_and_upload(tmp_path):
    raw = b"timestamp,kind,variable,note,precision_seconds\n2026-01-01 03:00:00,restart,,after trip,\n2026-01-01 03:00:00,restart,,dup,\nbad,alarm,,,\n2026-01-01 03:30:00,alarm,temperature,,x\n"
    rows = events_from_csv(raw)
    assert rows[0]["variable"] is None and "precision_seconds" not in rows[0] and rows[3]["precision_seconds"] == "x"
    out = normalize_events(rows, tz="Asia/Kolkata")
    assert len(out["events"]) == 1 and len(out["duplicates"]) == 1 and len(out["rejected"]) == 2  # unparseable time; bad precision
    with pytest.raises(ValueError, match="needs columns"):
        events_from_csv(b"when,what\n1,2\n")
    c = TestClient(create_app(data_dir=tmp_path))
    ds = c.post("/api/datasets/upload", files={"file": ("plant.csv", csv_with_times(), "text/csv")}, data={"time_column": "ts", "timezone": "Asia/Kolkata"})
    assert ds.status_code == 200 and ds.json()["time_axis"]["source_column"] == "ts"
    did = ds.json()["dataset_id"]
    r = c.post(f"/api/datasets/{did}/events/upload", files={"file": ("e.csv", raw, "text/csv")}, data={"source": "CMMS", "timezone": "Asia/Kolkata"})
    assert r.status_code == 200 and r.json()["source"] == "CMMS" and len(r.json()["rejected"]) == 2
    aligned = c.post(f"/api/datasets/{did}/events/{r.json()['event_set_id']}/align").json()
    assert aligned["time_axis"]["column"] == "ts" and aligned["placed"][0]["row"] == 171  # 10800 s = 60*i + 540
    assert c.post(f"/api/datasets/{did}/events/upload", files={"file": ("e.csv", b"a,b\n1,2\n", "text/csv")}, data={"source": "x"}).status_code == 400
    assert c.post("/api/datasets/upload", files={"file": ("p.csv", csv_with_times(), "text/csv")}, data={"time_column": "nope"}).status_code == 400


def test_align_to_times_boundaries():
    t = pd.DatetimeIndex(pd.to_datetime(["2026-01-01T00:00:00Z", "2026-01-01T00:01:00Z", "2026-01-01T00:02:00Z"]))
    ev = lambda ts, p=0.0: {"timestamp_utc": ts, "kind": "alarm", "variable": None, "source_index": 0, "precision_seconds": p}  # noqa: E731
    out = align_to_times([ev("2025-12-31T23:59:59Z"), ev("2026-01-01T00:00:00Z"), ev("2026-01-01T00:01:59Z"),
                          ev("2026-01-01T00:03:00Z"), ev("2026-01-01T00:03:01Z"), ev("2026-01-01T00:01:00Z", 61)], t)
    assert [p["row"] for p in out["placed"]] == [0, 1, 2, 1]  # last sample + one median interval is still inside
    assert len(out["outside_dataset"]) == 2 and out["placed"][3]["row_range"] == [-1, 2]  # +-61 s may reach before the first row and out["placed"][3]["ambiguous_row"]
