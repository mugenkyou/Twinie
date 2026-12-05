"""Records one run's stages and events as they really happen, and persists them so a client can recover them.

Timestamps are taken when a stage actually begins and ends, so durations are measurements. The live record is
rewritten atomically after every event (`<dir>/exec_<run_id>.json`); the final snapshot is also embedded in the
write-once investigation run. Events are append-only, numbered from 1, and carry only JSON-serialisable payloads.
Limitation: execution is process-local. A run in progress when the API stops is reported as interrupted on reload.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import math
import re
from pathlib import Path
import threading
import time
from typing import Any
import uuid

from twinie.application.execution.model import (DEPENDENCIES, EXECUTION_VERSION, OVERALL_FROM_WORKFLOW, STAGE_ORDER,
                                                STATUS_FROM_WORKFLOW, TERMINAL, execution_graph)

log = logging.getLogger("twinie.execution")
_EVENT_FOR_STATUS = {"COMPLETED": "STAGE_COMPLETED", "ABSTAINED": "STAGE_ABSTAINED", "FAILED": "STAGE_FAILED",
                     "AWAITING_INPUT": "STAGE_AWAITING_INPUT", "SKIPPED": "STAGE_SKIPPED"}
_RUN_EVENT = {"COMPLETED": "RUN_COMPLETED", "ABSTAINED": "RUN_ABSTAINED", "FAILED": "RUN_FAILED",
              "AWAITING_INPUT": "RUN_AWAITING_INPUT"}


def _ts() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def new_run_id() -> str:
    return f"run_{uuid.uuid4().hex[:12]}"


class ExecutionRecorder:
    def __init__(self, run_id: str | None, dataset_id: str, treatment: str, outcome: str, dataset_fingerprint: str | None,
                 *, workflow_version: str, registry: "ExecutionRegistry | None" = None) -> None:
        self.run_id = run_id or new_run_id()
        self._lock = threading.RLock()
        self._registry = registry
        self._t0 = time.perf_counter()
        self._begun: dict[str, float] = {}
        self.record: dict[str, Any] = {
            "run_id": self.run_id, "execution_version": EXECUTION_VERSION, "workflow_version": workflow_version,
            "dataset_id": dataset_id, "dataset_fingerprint": dataset_fingerprint, "treatment": treatment,
            "outcome": outcome, "configuration_fingerprint": None, "canonical_configuration": None,
            "started_at": _ts(), "finished_at": None, "duration_ms": None, "overall_status": "RUNNING",
            "headline": None, "graph": execution_graph(), "warnings": [], "failures": [], "abstentions": [],
            "provenance": {"process": "local", "note": "Execution is process-local; see docs."},
            "stages": [{"stage_id": f"{run_id or ''}:{n}".strip(":"), "stage_name": n, "status": "PENDING",
                        "started_at": None, "finished_at": None, "duration_ms": None, "dependencies": list(DEPENDENCIES[n]),
                        "summary": None, "input_reference": None, "output_reference": None, "configuration": None,
                        "evidence": [], "assumptions": [], "warnings": [], "error": None, "skip_reason": None}
                       for n in STAGE_ORDER],
            "events": [],
        }
        for s in self.record["stages"]:
            s["stage_id"] = f"{self.run_id}:{s['stage_name']}"
        self.event("RUN_CREATED", payload={"dataset_id": dataset_id, "treatment": treatment, "outcome": outcome})
        if registry is not None:
            registry.attach(self)

    # ---- internals
    def _stage(self, name: str) -> dict[str, Any]:
        for s in self.record["stages"]:
            if s["stage_name"] == name:
                return s
        raise KeyError(f"Unknown execution stage: {name}")

    def event(self, type_: str, stage: str | None = None, payload: dict[str, Any] | None = None) -> None:
        with self._lock:
            ev = {"event_id": f"{self.run_id}:{len(self.record['events']) + 1}", "run_id": self.run_id,
                  "stage_id": f"{self.run_id}:{stage}" if stage else None, "type": type_, "timestamp": _ts(),
                  "sequence": len(self.record["events"]) + 1, "payload": json.loads(json.dumps(payload or {}, default=str))}
            self.record["events"].append(ev)
            self._persist()

    def _persist(self) -> None:
        if self._registry is not None:
            self._registry.persist(self)

    # ---- stage lifecycle
    def begin(self, stage: str, configuration: dict[str, Any] | None = None, input_reference: Any = None) -> None:
        with self._lock:
            s = self._stage(stage)
            if s["status"] != "PENDING":
                return
            s.update(status="RUNNING", started_at=_ts(), configuration=configuration, input_reference=input_reference)
            self._begun[stage] = time.perf_counter()
            self.event("STAGE_STARTED", stage)

    def end(self, stage: str, workflow_status: str, summary: str, **detail: Any) -> None:
        """Close a stage with the workflow's own status word (ok/warning/needs_input/abstained/failed/skipped)."""
        status = STATUS_FROM_WORKFLOW[workflow_status]
        with self._lock:
            s = self._stage(stage)
            if s["status"] in TERMINAL:
                return
            if s["status"] == "PENDING" and status != "SKIPPED":
                self.begin(stage)
            now = _ts()
            t0 = self._begun.get(stage)
            s.update(status=status, summary=summary, finished_at=now,
                     duration_ms=None if status == "SKIPPED" or t0 is None else round((time.perf_counter() - t0) * 1000, 3))
            if status == "SKIPPED":
                s["skip_reason"] = summary
                s["started_at"] = None
            if status == "FAILED":
                s["error"] = summary
                self.record["failures"].append({"stage": stage, "reason": summary})
            if status == "ABSTAINED":
                self.record["abstentions"].append({"stage": stage, "reason": summary})
            if workflow_status == "warning":
                s["warnings"].append(summary)
                self.record["warnings"].append({"stage": stage, "message": summary})
                self.event("WARNING_RAISED", stage, {"message": summary})
            for key in ("output_reference", "evidence", "assumptions", "configuration", "input_reference"):
                if key in detail and detail[key] is not None:
                    s[key] = detail[key]
            self.event(_EVENT_FOR_STATUS[status], stage, {"summary": summary})

    def set_configuration(self, canonical_config: dict[str, Any], fingerprint: str, text: str) -> None:
        with self._lock:
            self.record["configuration_fingerprint"] = fingerprint
            self.record["canonical_configuration"] = json.loads(text)

    def finish(self, workflow_status: str, headline: str) -> dict[str, Any]:
        with self._lock:
            overall = OVERALL_FROM_WORKFLOW[workflow_status]
            self.record.update(overall_status=overall, headline=headline, finished_at=_ts(),
                               duration_ms=round((time.perf_counter() - self._t0) * 1000, 3))
            self.event(_RUN_EVENT[overall], payload={"headline": headline})
            return self.snapshot()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return json.loads(json.dumps(self.record))


def _sanitize_non_finite(obj: Any) -> Any:
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: _sanitize_non_finite(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize_non_finite(v) for v in obj]
    return obj


class ExecutionRegistry:
    """Live recorders in memory plus their durable JSON files, so a refreshed browser can recover a run."""

    def __init__(self, directory: Path) -> None:
        self.directory = Path(directory)
        self._lock = threading.Lock()
        self._live: dict[str, ExecutionRecorder] = {}

    def attach(self, rec: ExecutionRecorder) -> None:
        with self._lock:
            self._live[rec.run_id] = rec

    def persist(self, rec: ExecutionRecorder) -> None:
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            path = self.directory / f"exec_{rec.run_id}.json"
            tmp = path.with_suffix(f".{threading.get_ident()}.tmp")
            try:
                payload = json.dumps(rec.record, allow_nan=False)
            except ValueError:
                log.warning("Sanitizing non-finite float before persisting execution record %s", rec.run_id)
                payload = json.dumps(_sanitize_non_finite(rec.record), allow_nan=False)
            tmp.write_text(payload, encoding="utf-8")
            tmp.replace(path)
        except OSError:
            log.exception("Could not persist execution record %s", rec.run_id)

    _ID = re.compile(r"^run_[0-9a-f]{12}$")

    def get(self, run_id: str) -> dict[str, Any] | None:
        if not self._ID.match(run_id):  # also keeps the id out of any filesystem path
            return None
        with self._lock:
            rec = self._live.get(run_id)
        if rec is not None:
            return rec.snapshot()
        path = self.directory / f"exec_{run_id}.json"
        if not path.is_file():
            return None
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            log.warning("Unreadable execution record %s", path.name)
            return None
        if record.get("overall_status") == "RUNNING":  # written by a process that is no longer running it
            record["overall_status"] = "FAILED"
            record["headline"] = "Interrupted: the API stopped while this run was in progress."
            record["interrupted"] = True
        return record

    def events(self, run_id: str, after: int = 0) -> list[dict[str, Any]] | None:
        record = self.get(run_id)
        return None if record is None else [e for e in record["events"] if e["sequence"] > after]

    def list(self) -> list[dict[str, Any]]:
        out = []
        if self.directory.is_dir():
            for p in self.directory.glob("exec_run_*.json"):
                rec = self.get(p.stem.removeprefix("exec_"))
                if rec:
                    out.append(rec)
        return sorted(out, key=lambda r: r["started_at"], reverse=True)
