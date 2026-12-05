"""Write-once JSON store for saved investigations.

Each investigation is one file, `<dir>/inv_<id>.json`, written once and never rewritten. A SHA-256 of the
canonical record is stored inside it and re-checked on load, so an edited file is reported, not trusted
silently. Records carry `record_version` so a later ledger (Phase 4) can read or migrate them.
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
from pathlib import Path
import threading
from typing import Any

log = logging.getLogger("twinie.investigations")
RECORD_VERSION = 1


def investigation_summary(record: dict[str, Any]) -> dict[str, Any]:
    """Project stored metadata without deriving evidence for legacy records."""
    keys = ("investigation_id", "title", "created_at", "dataset_id", "report_id", "model_id",
            "identification_id", "estimate_id", "treatment", "outcome", "identification_status",
            "estimate_status", "ci_test", "setpoint_exogeneity_assumed", "integrity",
            "parent_dataset_label", "process_context", "dataset_spec_id")
    return {
        **{key: record.get(key) for key in keys},
        "dataset_label": (record.get("dataset") or {}).get("label"),
        "evidence_class": ((record.get("estimate") or {}).get("estimate") or {}).get("evidence_class"),
    }


def record_digest(record: dict[str, Any]) -> str:
    body = {k: v for k, v in record.items() if k not in ("integrity_sha256", "integrity")}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False)
                          .encode("utf-8")).hexdigest()


class InvestigationStore:
    """Saved investigations, loaded from disk at start-up and appended to, never modified.

    `prefix` and `id_field` let the causal memory ledger (twinie.memory) reuse the same write-once store.
    """

    def __init__(self, directory: Path, prefix: str = "inv", id_field: str = "investigation_id") -> None:
        self.directory = Path(directory)
        self.prefix, self.id_field = prefix, id_field
        self._lock = threading.Lock()
        self._records: dict[str, dict[str, Any]] = {}
        self._skipped: set[str] = set()
        self.refresh()

    def refresh(self) -> None:
        """Load records written since the last scan, e.g. by another Twinie process (API and MCP share a dir)."""
        if not self.directory.is_dir():
            return
        with self._lock:  # background runs add records while request threads list them
            for path in sorted(self.directory.glob(f"{self.prefix}_*.json")):
                if path.stem in self._records or path.name in self._skipped:
                    continue
                try:
                    record = json.loads(path.read_text(encoding="utf-8"))
                    if not isinstance(record, dict) or record.get(self.id_field) != path.stem:
                        raise ValueError(f"{self.id_field} does not match the file name")
                    if not isinstance(record.get("created_at"), str):
                        raise ValueError("created_at is missing or invalid")
                    digest = record_digest(record)
                except (OSError, ValueError) as exc:  # one bad file must not hide the others
                    log.warning("Skipping unreadable record %s: %s", path.name, exc)
                    self._skipped.add(path.name)
                    continue
                if "integrity_sha256" not in record:
                    record["integrity"] = "unverified"  # saved before Phase 3.5 digests
                else:
                    record["integrity"] = "ok" if record["integrity_sha256"] == digest else "mismatch"
                if record["integrity"] == "mismatch":
                    log.warning("Record %s does not match its stored digest", path.name)
                self._records[record[self.id_field]] = record

    def add(self, record: dict[str, Any]) -> dict[str, Any]:
        record = {**record, "record_version": RECORD_VERSION}
        record["integrity_sha256"] = record_digest(record)
        text = json.dumps(record, allow_nan=False, indent=1)
        with self._lock:
            self.directory.mkdir(parents=True, exist_ok=True)
            path = self.directory / f"{record[self.id_field]}.json"
            tmp = path.with_suffix(".tmp")
            tmp.write_text(text, encoding="utf-8")
            if path.exists():  # ids are random; refuse rather than overwrite history
                tmp.unlink()
                raise FileExistsError(f"Record {path.stem} already exists.")
            tmp.replace(path)
            self._records[record[self.id_field]] = {**record, "integrity": "ok"}
        return self.get(record[self.id_field])

    def get(self, investigation_id: str) -> dict[str, Any] | None:
        if investigation_id not in self._records:
            self.refresh()
        record = self._records.get(investigation_id)
        return copy.deepcopy(record) if record is not None else None

    def list(self) -> list[dict[str, Any]]:
        self.refresh()
        with self._lock:
            records = list(self._records.values())
        return sorted((copy.deepcopy(r) for r in records), key=lambda r: r["created_at"], reverse=True)

    def __len__(self) -> int:
        self.refresh()
        return len(self._records)
