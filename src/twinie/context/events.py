"""Operational events (maintenance, alarms, setpoint changes, ...) and their alignment to telemetry rows.

Events are context. They are never fed to discovery and never become edges: that an event precedes a change in
a sensor is a hint worth investigating, not a causal direction. Nothing is dropped silently: events that cannot
be used are returned in `rejected` with a reason, repeats in `duplicates`.
"""
from __future__ import annotations

import io
from typing import Any, Iterable, Optional
from zoneinfo import ZoneInfo

import pandas as pd

KINDS = ("maintenance", "equipment_replacement", "operator_adjustment", "setpoint_change", "alarm",
         "shutdown", "restart", "production_change", "control_system_change", "other")
MAX_EVENTS = 10_000
INTERPRETATION = ("Events are operational context aligned by clock time. Alignment is not evidence that an event "
                  "caused a change in any variable.")


def _utc(value: Any, tz: str) -> pd.Timestamp:
    """Parse a timestamp; naive values are read in `tz`. Ambiguous or non-existent local times are errors."""
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ValueError("missing timestamp")
    ts = pd.Timestamp(value)
    if pd.isna(ts):
        raise ValueError("missing timestamp")
    if ts.tzinfo is None:
        ts = ts.tz_localize(ZoneInfo(tz), ambiguous="raise", nonexistent="raise")
    return ts.tz_convert("UTC")


def normalize_events(raw: Iterable[dict[str, Any]], *, tz: str, declared_variables: Optional[set[str]] = None) -> dict[str, Any]:
    """Validate, convert to UTC, de-duplicate and time-order events, keeping the source row of each."""
    raw = list(raw)
    if len(raw) > MAX_EVENTS:
        raise ValueError(f"at most {MAX_EVENTS} events per upload.")
    good: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for i, e in enumerate(raw):
        def bad(reason: str) -> None:
            rejected.append({"source_index": i, "reason": reason, "original": {k: str(v)[:80] for k, v in e.items()}})
        if not isinstance(e, dict):
            bad("event must be an object")
            continue
        kind, var = e.get("kind"), e.get("variable")
        if kind not in KINDS:
            bad(f"kind must be one of {list(KINDS)}")
            continue
        if var is not None and declared_variables is not None and var not in declared_variables:
            bad(f"variable {var!r} is not declared in the dataset specification")
            continue
        prec = e.get("precision_seconds", 0)
        if isinstance(prec, bool) or not isinstance(prec, (int, float)) or prec < 0:
            bad("precision_seconds must be a non-negative number")
            continue
        try:
            t = _utc(e.get("timestamp"), tz)
        except (ValueError, TypeError, OverflowError) as exc:  # includes ambiguous / non-existent DST times
            bad(f"timestamp: {exc}")
            continue
        good.append({"source_index": i, "timestamp_utc": t.isoformat(), "original_timestamp": str(e.get("timestamp")),
                     "kind": kind, "variable": var, "event_id": e.get("event_id"), "note": e.get("note"),
                     "precision_seconds": float(prec)})
    out_of_order = sum(1 for a, b in zip(good, good[1:]) if pd.Timestamp(b["timestamp_utc"]) < pd.Timestamp(a["timestamp_utc"]))
    good.sort(key=lambda r: (pd.Timestamp(r["timestamp_utc"]), r["source_index"]))
    events, duplicates, seen = [], [], set()
    for r in good:
        key = (r["timestamp_utc"], r["kind"], r["variable"])
        if key in seen:
            duplicates.append(r)
        else:
            seen.add(key)
            events.append(r)
    return {"events": events, "rejected": rejected, "duplicates": duplicates, "out_of_order_count": out_of_order,
            "input_count": len(raw)}


def align_to_rows(events: list[dict[str, Any]], *, start: str, tz: str, cadence_seconds: float, clock_uncertainty: float,
                  n_rows: int, row_offset: int = 0) -> dict[str, Any]:
    """Place events on a row clock: row i of the (parent) data is at start + i * cadence.

    Each event gets the row it falls in plus the range of rows it could fall in once event precision and clock
    uncertainty are allowed for. `row_offset` is the first row of a window within its parent.
    """
    t0 = _utc(start, tz)
    placed, outside = [], []
    by_row: dict[int, list[int]] = {}
    for e in events:
        dt = (pd.Timestamp(e["timestamp_utc"]) - t0).total_seconds()
        slack = e["precision_seconds"] + clock_uncertainty
        row = int(dt // cadence_seconds)
        lo, hi = int((dt - slack) // cadence_seconds), int((dt + slack) // cadence_seconds)
        local = row - row_offset
        item = {"source_index": e["source_index"], "kind": e["kind"], "variable": e["variable"],
                "row": local, "row_range": [lo - row_offset, hi - row_offset], "ambiguous_row": lo != hi}
        if 0 <= local < n_rows:
            placed.append(item)
            by_row.setdefault(local, []).append(e["source_index"])
        else:
            outside.append(item)
    return {"placed": placed, "outside_dataset": outside, "rows_with_multiple_events": sorted(r for r, v in by_row.items() if len(v) > 1),
            "ambiguous_count": sum(p["ambiguous_row"] for p in placed), "interpretation": INTERPRETATION}


def events_from_csv(raw: bytes) -> list[dict[str, Any]]:
    """Read an event log CSV (columns: timestamp, kind; optional variable, note, event_id, precision_seconds).

    Values stay as text so that `normalize_events` is the one place that accepts or rejects them.
    """
    try:
        df = pd.read_csv(io.BytesIO(raw), dtype=str, keep_default_na=False)
    except (UnicodeDecodeError, pd.errors.EmptyDataError, pd.errors.ParserError) as exc:
        raise ValueError(f"cannot parse the events CSV: {exc}") from exc
    missing = {"timestamp", "kind"} - set(df.columns)
    if missing:
        raise ValueError(f"the events CSV needs columns timestamp and kind; missing {sorted(missing)}.")
    if len(df) > MAX_EVENTS:
        raise ValueError(f"at most {MAX_EVENTS} events per upload.")
    out = []
    for row in df.to_dict("records"):
        e: dict[str, Any] = {k: (v if v != "" else None) for k, v in row.items()}
        if e.get("precision_seconds") is not None:
            try:
                e["precision_seconds"] = float(e["precision_seconds"])
            except ValueError:
                pass  # left as text: normalize_events rejects it with a reason
        elif "precision_seconds" in e:
            del e["precision_seconds"]
        out.append(e)
    return out


def align_to_times(events: list[dict[str, Any]], times: pd.DatetimeIndex, *, clock_uncertainty: float = 0.0) -> dict[str, Any]:
    """Place events on the actual row timestamps (UTC, strictly increasing), so irregular sampling is respected.

    An event belongs to the last row at or before it, and is outside the data if it falls before the first row or
    more than one median sampling interval after the last.
    """
    gap = pd.Timedelta(seconds=float(pd.Series(times).diff().dropna().dt.total_seconds().median())) if len(times) > 1 else pd.Timedelta(0)
    placed, outside, by_row = [], [], {}
    for e in events:
        t = pd.Timestamp(e["timestamp_utc"])
        slack = pd.Timedelta(seconds=e["precision_seconds"] + clock_uncertainty)
        row = int(times.searchsorted(t, side="right")) - 1
        lo, hi = int(times.searchsorted(t - slack, side="right")) - 1, int(times.searchsorted(t + slack, side="right")) - 1
        item = {"source_index": e["source_index"], "kind": e["kind"], "variable": e["variable"], "row": row,
                "row_range": [lo, hi], "ambiguous_row": lo != hi}
        if row < 0 or t > times[-1] + gap:
            outside.append(item)
        else:
            placed.append(item)
            by_row.setdefault(row, []).append(e["source_index"])
    return {"placed": placed, "outside_dataset": outside, "rows_with_multiple_events": sorted(r for r, v in by_row.items() if len(v) > 1),
            "ambiguous_count": sum(p["ambiguous_row"] for p in placed), "interpretation": INTERPRETATION}
