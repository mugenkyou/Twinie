"""Dataset context service: specifications, operational events and graph snapshots.

Reached as `TwinieService.context`. It reads datasets through the parent service and writes its own write-once
records (same store and integrity digest as saved investigations), keyed by dataset fingerprint so a record
survives a restart even though dataset ids do not. A window shares its parent's context.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any
import uuid

from pydantic import ValidationError

from twinie.application.investigations import InvestigationStore
from twinie.context.events import KINDS, align_to_rows, normalize_events
from twinie.context.spec import SPEC_VERSION, DatasetSpec, assess_capabilities, check_against_frame

if TYPE_CHECKING:
    from twinie.application.service import TwinieService


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ContextService:
    def __init__(self, service: "TwinieService", root: Path) -> None:
        self.s = service
        self.specs = InvestigationStore(root / "specs", "spec", "spec_id")
        self.events = InvestigationStore(root / "events", "evt", "event_set_id")

    def _err(self, message: str, kind: str = "invalid"):
        from twinie.application.service import ServiceError

        return ServiceError(message, kind)

    def fingerprint(self, dataset_id: str) -> str:
        """Fingerprint context is keyed on: a window uses its parent's, since it is a slice of the same data."""
        meta = self.s.get_dataset(dataset_id)
        if meta["parent_dataset_id"]:
            meta = self.s.get_dataset(meta["parent_dataset_id"])
        return meta["dataset_fingerprint"]

    # ------------------------------------------------------------------ specification
    def attach_specification(self, dataset_id: str, spec: dict[str, Any]) -> dict[str, Any]:
        """Validate a specification against the dataset and save it as the next version. Errors reject it."""
        try:
            parsed = DatasetSpec.model_validate(spec)
        except ValidationError as exc:
            raise self._err("Invalid dataset specification: " + "; ".join(
                f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:8])) from exc
        data = self.s._data(dataset_id)
        check = check_against_frame(parsed, data)
        if check["errors"]:
            raise self._err("Specification does not match the data: " + " ".join(check["errors"]))
        fp = self.fingerprint(dataset_id)
        version = len([r for r in self.specs.list() if r["dataset_fingerprint"] == fp]) + 1
        record = self.specs.add({
            "spec_id": f"spec_{uuid.uuid4().hex[:12]}", "created_at": _now(), "dataset_fingerprint": fp,
            "spec_version": version, "schema_version": SPEC_VERSION, "spec": parsed.model_dump(mode="json"),
            "warnings": check["warnings"]})
        return record

    def get_specification(self, dataset_id: str) -> dict[str, Any] | None:
        """The latest saved specification for this dataset's data, or None."""
        fp = self.fingerprint(dataset_id)
        mine = [r for r in self.specs.list() if r["dataset_fingerprint"] == fp]
        return max(mine, key=lambda r: r["spec_version"]) if mine else None

    def assess(self, dataset_id: str) -> dict[str, Any]:
        record = self.get_specification(dataset_id)
        columns = self.s.get_dataset(dataset_id)["columns"]
        spec = DatasetSpec.model_validate(record["spec"]) if record else None
        return {"dataset_id": dataset_id, "spec_id": record["spec_id"] if record else None,
                "spec_version": record["spec_version"] if record else None,
                "dataset_fingerprint": self.fingerprint(dataset_id), **assess_capabilities(spec, columns)}

    # ------------------------------------------------------------------ operational events
    def ingest_events(self, dataset_id: str, events: list[dict[str, Any]], source: str,
                      timezone_name: str | None = None) -> dict[str, Any]:
        """Normalise and save an event set for this dataset. Unusable events are reported, never dropped silently."""
        if not source or len(source) > 200:
            raise self._err("source (where these events came from) is required, up to 200 characters.")
        rec = self.get_specification(dataset_id)
        spec = rec["spec"] if rec else None
        tz = timezone_name or (spec["time"]["timezone"] if spec and spec.get("time") else "UTC")
        declared = {v["id"] for v in spec["variables"]} if spec else None
        try:
            result = normalize_events(events, tz=tz, declared_variables=declared)
        except (ValueError, KeyError) as exc:
            raise self._err(f"Invalid events: {exc}") from exc
        if not result["events"]:
            raise self._err("No usable events: " + "; ".join(r["reason"] for r in result["rejected"][:3]) if result["rejected"]
                            else "No events supplied.")
        return self.events.add({
            "event_set_id": f"evt_{uuid.uuid4().hex[:12]}", "created_at": _now(), "source": source, "timezone": tz,
            "dataset_fingerprint": self.fingerprint(dataset_id), "spec_id": rec["spec_id"] if rec else None,
            "kinds_allowed": list(KINDS), **result})

    def list_event_sets(self, dataset_id: str) -> list[dict[str, Any]]:
        fp = self.fingerprint(dataset_id)
        return [{k: r[k] for k in ("event_set_id", "created_at", "source", "timezone", "spec_id")}
                | {"event_count": len(r["events"]), "rejected_count": len(r["rejected"]),
                   "duplicate_count": len(r["duplicates"])}
                for r in self.events.list() if r["dataset_fingerprint"] == fp]

    def get_event_set(self, event_set_id: str) -> dict[str, Any]:
        rec = self.events.get(event_set_id)
        if rec is None:
            raise self._err(f"Unknown event_set_id {event_set_id!r}.", "not_found")
        return rec

    def align_events(self, dataset_id: str, event_set_id: str) -> dict[str, Any]:
        """Place an event set on the dataset's row clock. Needs a declared time axis; never infers one."""
        ev = self.get_event_set(event_set_id)
        if ev["dataset_fingerprint"] != self.fingerprint(dataset_id):
            raise self._err("These events were ingested for different data (dataset fingerprint differs).")
        rec = self.get_specification(dataset_id)
        t = rec["spec"].get("time") if rec else None
        if not t or not t.get("start") or not t.get("cadence_seconds"):
            raise self._err("Alignment needs a specification with a row clock (time.start and time.cadence_seconds).")
        meta = self.s.get_dataset(dataset_id)
        out = align_to_rows(ev["events"], start=t["start"], tz=t["timezone"], cadence_seconds=t["cadence_seconds"],
                            clock_uncertainty=t["clock_uncertainty_seconds"], n_rows=meta["row_count"],
                            row_offset=(meta["window"] or {}).get("start", 0))
        return {"dataset_id": dataset_id, "event_set_id": event_set_id, "spec_id": rec["spec_id"],
                "dataset_fingerprint": ev["dataset_fingerprint"], "row_clock": {k: t[k] for k in ("start", "timezone", "cadence_seconds", "clock_uncertainty_seconds")},
                "rejected_count": len(ev["rejected"]), "duplicate_count": len(ev["duplicates"]), **out}
