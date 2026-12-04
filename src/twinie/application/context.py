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
from twinie.context.spec import SPEC_VERSION, DatasetSpec, assess_capabilities, check_against_frame

if TYPE_CHECKING:
    from twinie.application.service import TwinieService


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ContextService:
    def __init__(self, service: "TwinieService", root: Path) -> None:
        self.s = service
        self.specs = InvestigationStore(root / "specs", "spec", "spec_id")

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
