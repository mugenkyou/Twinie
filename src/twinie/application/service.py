"""Twinie application service: the one implementation behind the MCP server and the HTTP API.

Interfaces (integrations/mcp/server.py, apps/api/twinie_api/main.py) only translate transport details
and errors. Validation, discovery, SCM building, identification, estimation, abstention and
investigation persistence all happen here, by calling the engine.

All results are JSON-safe dicts. Errors are ServiceError with a kind: "not_found", "invalid" or
"too_large". Session artifacts live in memory; saved investigations live on disk (InvestigationStore).
Causal memory (twinie.memory) is advisory: it is read after an analysis step and written after a save, never fed
into discovery, identification or estimation, and a memory failure never fails the analysis.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
from importlib import resources
from contextlib import contextmanager, nullcontext
import io
import json
import logging
import math
import os
import re
from pathlib import Path
import threading
from typing import Any, Callable, ContextManager, Iterator, Literal
from urllib.parse import urlsplit
import uuid

import pandas as pd

from twinie.application.context import ContextService
from twinie.application.investigations import InvestigationStore, investigation_summary
from twinie.application.session import SessionRegistry
from twinie.engine.causal_model.builder import canonical_edges, compute_dataset_fingerprint
from twinie.engine.discovery.config import DiscoveryConfig
from twinie.engine.evidence import EvidenceClass
from twinie.intelligence.adaptive import RoutingInputs, decide, regime_fit
from twinie.intelligence.routing import known_estimate_caveats
from twinie.memory import CausalMemory, MemoryContext, RegimeMetadata, extract_evidence

log = logging.getLogger("twinie.service")

ErrorKind = Literal["not_found", "invalid", "too_large", "busy"]

PERMITTED_OBSERVABLE_COLUMNS = frozenset({
    "machine_load_setpoint", "machine_load", "coolant_setpoint", "coolant_flow",
    "temperature", "vibration", "pressure", "failure",
})
EXOGENEITY_ACK_MESSAGE = (
    "enforce_setpoint_tiers assumes setpoints have no observed or latent causes; "
    "set acknowledge_setpoint_exogeneity=true to accept that assumption explicitly."
)
TWINIE_ROOT = Path(__file__).resolve().parents[3]


class ServiceError(ValueError):
    def __init__(self, message: str, kind: ErrorKind = "invalid") -> None:
        super().__init__(message)
        self.kind = kind


def default_data_dir() -> Path:
    """TWINIE_DATA_DIR, else <repo>/data in a source checkout, else ~/.twinie/data for an installed package."""
    if os.environ.get("TWINIE_DATA_DIR"):
        return Path(os.environ["TWINIE_DATA_DIR"])
    if (TWINIE_ROOT / "pyproject.toml").is_file():
        return TWINIE_ROOT / "data"
    return Path.home() / ".twinie" / "data"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _now_us() -> str:
    """Routing records are ordered by time; second resolution would tie decisions made in the same second."""
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _json_rows(df: pd.DataFrame) -> list[dict[str, Any]]:
    clean = df.replace([float("inf"), float("-inf")], None)
    return clean.astype(object).where(clean.notna(), None).to_dict(orient="records")


def _finite(x: Any) -> float | None:
    x = float(x)
    return x if math.isfinite(x) else None


class TwinieService:
    """Stateful session over the Twinie engine. Thread-safe for the API's worker threads."""

    def __init__(self, data_dir: Path | None = None) -> None:
        from twinie.application.execution import ExecutionRegistry

        root = Path(data_dir or default_data_dir())
        self.registry = SessionRegistry()
        self.investigations = InvestigationStore(root / "investigations")
        self.memory = CausalMemory(root / "memory")
        self.routing_decisions = InvestigationStore(root / "routing" / "decisions", "rd", "decision_id")
        self.routing_events = InvestigationStore(root / "routing" / "events", "re", "event_id")  # acceptances, outcomes
        self.investigation_runs = InvestigationStore(root / "investigation_runs", "run", "run_id")
        self.executions = ExecutionRegistry(root / "executions")
        self.experiments = InvestigationStore(root / "experiments", "exp", "experiment_id")
        self.counterfactuals = InvestigationStore(root / "counterfactuals", "cf", "counterfactual_id")
        self.context = ContextService(self, root)
        self._tls = threading.local()
        self._lock = threading.Lock()
        self._datasets: dict[str, dict[str, Any]] = {}
        self._simulators: dict[str, dict[str, int]] = {}  # dataset_id -> {seed, n_observations} for simulator loads only
        self._quality: dict[str, dict[str, Any]] = {}
        self._regime: dict[str, dict[str, Any]] = {}
        self._reports: dict[str, dict[str, Any]] = {}
        self._report_cache: dict[str, str] = {}  # discovery is seeded: identical request -> same report
        self._identifications: dict[str, dict[str, Any]] = {}
        self._estimates: dict[str, dict[str, Any]] = {}

    # ------------------------------------------------------------------ lookups
    def _data(self, dataset_id: str) -> pd.DataFrame:
        try:
            return self.registry.get_dataset(dataset_id)
        except KeyError as exc:
            raise ServiceError(f"Unknown dataset_id {dataset_id!r}.", "not_found") from exc
        except ValueError as exc:
            raise ServiceError(f"Invalid dataset_id {dataset_id!r}: {exc}") from exc

    def _report(self, report_id: str, dataset_id: str):
        try:
            return self.registry.get_report(report_id, dataset_id=dataset_id)
        except KeyError as exc:
            raise ServiceError(f"Unknown report_id {report_id!r}.", "not_found") from exc
        except ValueError as exc:
            raise ServiceError(f"Invalid report_id {report_id!r} for dataset_id {dataset_id!r}: {exc}") from exc

    def _scm(self, model_id: str, dataset_id: str, report_id: str):
        try:
            return self.registry.get_scm(model_id, dataset_id=dataset_id, report_id=report_id)
        except KeyError as exc:
            raise ServiceError(f"Unknown model_id {model_id!r}.", "not_found") from exc
        except ValueError as exc:
            raise ServiceError(f"Invalid model_id {model_id!r} for the supplied dataset/report: {exc}") from exc

    @staticmethod
    def _stored(store: dict[str, Any], key: str, label: str) -> dict[str, Any]:
        item = store.get(key)
        if item is None:
            raise ServiceError(f"Unknown {label} {key!r}.", "not_found")
        return item

    # ------------------------------------------------------------------ telemetry
    @staticmethod
    def check_observable_frame(data: pd.DataFrame, generic: bool = False) -> None:
        """Reject CSV frames that are empty, non-numeric, or have duplicate or non-observable (oracle) columns.

        `generic` is the explicit opt-in for a non-factory dataset: any identifier-like column names are then allowed
        (oracle column names are still refused by the session registry).
        """
        if data.columns.has_duplicates:
            raise ServiceError("CSV file contains duplicate column names.")
        if generic:
            bad = [str(c) for c in data.columns if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]{0,63}", str(c))]
            if bad:
                raise ServiceError(f"Column names must be identifiers (letters, digits, '_', '.', '-'); got {bad}.")
            if len(data.columns) < 3:
                raise ServiceError("A generic dataset needs at least 3 numeric columns.")
        unexpected = [] if generic else sorted(str(c) for c in data.columns if str(c) not in PERMITTED_OBSERVABLE_COLUMNS)
        if unexpected:
            raise ServiceError(f"CSV contains non-observable or unsupported columns: {unexpected}.")
        if data.empty:
            raise ServiceError("CSV has a header but no rows.")
        non_numeric = [
            str(c) for c in data.columns
            if pd.api.types.is_bool_dtype(data[c]) or not pd.api.types.is_numeric_dtype(data[c])
        ]
        if non_numeric:
            raise ServiceError(f"Columns must be numeric; non-numeric: {non_numeric}.")

    def _register(self, data: pd.DataFrame, *, source: str, label: str | None,
                  parent: str | None = None, window: dict[str, int] | None = None,
                  schema_kind: str = "factory") -> dict[str, Any]:
        try:
            dataset_id = self.registry.register_dataset(data)
        except (TypeError, ValueError) as exc:
            raise ServiceError(str(exc)) from exc
        meta = {
            "dataset_id": dataset_id, "source": source, "label": label, "parent_dataset_id": parent,
            "window": window, "row_count": int(len(data)), "columns": [str(c) for c in data.columns],
            "dtypes": {str(c): str(t) for c, t in data.dtypes.items()},
            "missing": {str(c): int(v) for c, v in data.isna().sum().items()},
            "dataset_fingerprint": compute_dataset_fingerprint(data),
            "synthetic": source == "simulator" or bool(parent and self._datasets[parent]["synthetic"]),
            "schema_kind": schema_kind,  # "generic" only when loaded with the explicit generic opt-in
            "created_at": _now(),
        }
        with self._lock:
            self._datasets[dataset_id] = meta
        return dict(meta)

    def load_simulator(self, sample_count: int | None = None, seed: int | None = None) -> dict[str, Any]:
        if sample_count is not None and sample_count <= 0:
            raise ServiceError("sample_count must be a positive integer.")
        if seed is not None and seed < 0:
            raise ServiceError("seed must be a non-negative integer.")
        from twinie.engine.simulator.simulator import OBSERVABLE_COLUMNS, FactorySimulator, load_simulator_config

        config_resource = resources.files("twinie").joinpath("configs", "simulator.yaml")
        with resources.as_file(config_resource) as config_path:
            config = load_simulator_config(config_path)
        simulator = FactorySimulator(config, seed=seed)
        data = simulator.run(n_samples=sample_count)
        if tuple(data.columns) != OBSERVABLE_COLUMNS:
            raise RuntimeError("FactorySimulator.run() returned columns that do not match OBSERVABLE_COLUMNS.")
        meta = self._register(data, source="simulator",
                              label=f"simulator seed={seed if seed is not None else 'config'}")
        self._simulators[meta["dataset_id"]] = {"seed": simulator.seed, "n_observations": int(len(data))}
        return meta

    def load_factory_scenario(self, seed: int | None = None) -> dict[str, Any]:
        """The guided 'Factory Cooling Failure' scenario. No seed: the shipped, hash-verified telemetry the simulator
        generated (instant, reproducible). With a seed: new telemetry from the same simulator. Either way it is an
        ordinary simulator dataset entering the same pipeline; ground truth is never loaded here."""
        from twinie.application import scenarios as sc

        meta = sc.scenario_metadata()
        if seed is None:
            data = sc.load_canonical_frame()
            d = self._register(data, source="simulator", label=f"{meta['title']} (canonical, seed {meta['seed']})")
            self._simulators[d["dataset_id"]] = {"seed": meta["seed"], "n_observations": int(len(data))}
            origin, used_seed = "canonical", meta["seed"]
        else:
            d = self.load_simulator(meta["n_observations"], seed)
            origin, used_seed = "generated", seed
            with self._lock:
                self._datasets[d["dataset_id"]]["label"] = f"{meta['title']} (generated, seed {seed})"
        block = {k: meta[k] for k in ("scenario_id", "title", "description", "data_notice", "windows", "suggested_question",
                                       "preview_variables")} | {"origin": origin, "seed": used_seed}
        with self._lock:
            self._datasets[d["dataset_id"]]["scenario"] = block
            return dict(self._datasets[d["dataset_id"]])

    def scenario_card(self, points: int = 120) -> dict[str, Any]:
        """Metadata and a strided preview of the shipped telemetry for the entry screen. Registers nothing."""
        from twinie.application import scenarios as sc

        meta = sc.scenario_metadata()
        data = sc.load_canonical_frame()
        stride = max(1, len(data) // points)
        series = {c: [round(float(v), 4) for v in data[c].iloc[::stride]] for c in meta["preview_variables"]}
        keep = ("scenario_id", "title", "description", "data_notice", "seed", "n_observations", "columns", "windows",
                "suggested_question", "preview_variables", "approx_load_seconds", "csv_sha256")
        return {k: meta[k] for k in keep} | {"series": series, "series_stride": stride, "n_variables": len(meta["columns"])}

    def hypotheses(self, dataset_id: str, report_id: str, outcome: str, identification_id: str | None = None,
                   estimate_id: str | None = None) -> dict[str, Any]:
        """Candidate explanations read from this analysis chain's stored engine outputs (see engine/hypotheses.py)."""
        from twinie.engine.hypotheses import generate_hypotheses

        ds = self.get_dataset(dataset_id)
        rep = self.get_report(report_id)
        if rep["dataset_id"] != dataset_id:
            raise ServiceError("The discovery report belongs to another dataset.")
        parent = ds["parent_dataset_id"]
        regime = self._regime.get(dataset_id) or (self._regime.get(parent) if parent else None)
        ident = self._stored(self._identifications, identification_id, "identification_id")["identification"] if identification_id else None
        est = self._stored(self._estimates, estimate_id, "estimate_id")["estimate"] if estimate_id else None
        return generate_hypotheses(rep["report"], regime, outcome, ident, est)

    def investigation_hypotheses(self, investigation_id: str) -> dict[str, Any]:
        """Same function over a saved record, so a replay reads the stored evidence and never regenerates telemetry."""
        from twinie.engine.hypotheses import generate_hypotheses

        r = self.get_investigation(investigation_id)
        return generate_hypotheses(r["discovery"]["report"], r.get("regime"), r["outcome"], r.get("identification"),
                                   (r.get("estimate") or {}).get("estimate"))

    def simulate_intervention(self, dataset_id: str, control_variable: str, intervention_value: float,
                              sample_count: int | None = None, seed: int | None = None) -> dict[str, Any]:
        """Paired simulator comparison for a simulator-loaded dataset. Simulation only: never an observational estimate."""
        self.get_dataset(dataset_id)
        scenario = self._simulators.get(dataset_id)
        if scenario is None:
            raise ServiceError("simulate_intervention needs a dataset loaded from the simulator; windows and CSV "
                               "datasets have no simulator scenario.")
        if isinstance(intervention_value, bool) or not isinstance(intervention_value, (int, float)):
            raise ServiceError("intervention_value must be a number.")
        if sample_count is not None and (isinstance(sample_count, bool) or sample_count <= 0):
            raise ServiceError("sample_count must be a positive integer.")
        if seed is not None and (isinstance(seed, bool) or seed < 0):
            raise ServiceError("seed must be a non-negative integer.")
        from twinie.engine.simulator.intervention_simulation import simulate_intervention_comparison
        from twinie.engine.simulator.simulator import load_simulator_config

        with resources.as_file(resources.files("twinie").joinpath("configs", "simulator.yaml")) as config_path:
            config = load_simulator_config(config_path)
        try:
            result = simulate_intervention_comparison(
                config, scenario_id=dataset_id, control_variable=control_variable,
                intervention_value=intervention_value,
                seed=scenario["seed"] if seed is None else seed,
                n_observations=scenario["n_observations"] if sample_count is None else sample_count)
        except (TypeError, ValueError) as exc:
            raise ServiceError(f"Unable to simulate intervention: {exc}") from exc
        return {**result.to_dict(), "simulator_configuration": asdict(config)}

    def load_csv_path(self, path: str, time_column: str | None = None, timezone_name: str = "UTC",
                      generic: bool = False) -> dict[str, Any]:
        """Local CSV by path. MCP only (local stdio); the HTTP API never exposes filesystem paths."""
        parsed = urlsplit(path)
        is_windows_drive = len(parsed.scheme) == 1 and len(path) > 1 and path[1] == ":"
        if (parsed.scheme and not is_windows_drive) or parsed.netloc:
            raise ServiceError("path must be a local filesystem path, not a URL.")
        if path.startswith(("\\\\", "//")):
            raise ServiceError("network paths are not supported; provide a local CSV path.")
        csv_path = Path(path)
        if csv_path.suffix.lower() != ".csv":
            raise ServiceError("path must refer to a .csv file.")
        if not csv_path.exists():
            raise ServiceError(f"CSV file does not exist: {path!r}.")
        if not csv_path.is_file():
            raise ServiceError(f"CSV path is not a file: {path!r}.")
        try:
            data = pd.read_csv(csv_path)
        except (OSError, UnicodeDecodeError, pd.errors.EmptyDataError, pd.errors.ParserError) as exc:
            raise ServiceError(f"Unable to read CSV file {path!r}: {exc}") from exc
        return self._register_csv(data, csv_path.name[:64], time_column, timezone_name, generic)

    def load_csv_bytes(self, filename: str, raw: bytes, max_bytes: int, time_column: str | None = None,
                       timezone_name: str = "UTC", generic: bool = False) -> dict[str, Any]:
        if not filename.lower().endswith(".csv"):
            raise ServiceError("Upload must be a .csv file.")
        if len(raw) > max_bytes:
            raise ServiceError(f"CSV exceeds the {max_bytes // 2**20} MB upload limit.", "too_large")
        try:
            data = pd.read_csv(io.BytesIO(raw))
        except (UnicodeDecodeError, pd.errors.EmptyDataError, pd.errors.ParserError) as exc:
            raise ServiceError(f"Unable to parse CSV: {exc}") from exc
        return self._register_csv(data, Path(filename).name[:64], time_column, timezone_name, generic)

    def _register_csv(self, data: pd.DataFrame, label: str, time_column: str | None, timezone_name: str,
                      generic: bool = False) -> dict[str, Any]:
        """Validate a CSV frame and register it. A time column is split off first: the engine only sees numeric sensors."""
        times = None
        if time_column is not None:
            data, times = self.context.split_time_column(data, time_column, timezone_name)
        self.check_observable_frame(data, generic)
        meta = self._register(data, source="csv_upload", label=label, schema_kind="generic" if generic else "factory")
        if times is not None:
            self.context.register_time_axis(meta["dataset_id"], times, time_column, timezone_name)
            meta = self.get_dataset(meta["dataset_id"])
        return meta

    def create_window(self, dataset_id: str, start: int, end: int, label: str | None = None) -> dict[str, Any]:
        parent = self.get_dataset(dataset_id)
        if start < 0 or start >= end:
            raise ServiceError("Window must satisfy 0 <= start < end.")
        if end > parent["row_count"]:
            raise ServiceError(f"Window end {end} exceeds the dataset's {parent['row_count']} rows.")
        if label is not None and not (0 < len(label) <= 64):
            raise ServiceError("label must be 1-64 characters.")
        data = self._data(dataset_id).iloc[start:end]
        return self._register(data, source="window", label=label or f"rows {start}-{end}",
                              parent=dataset_id, window={"start": start, "end": end}, schema_kind=parent["schema_kind"])

    def list_datasets(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(m) for m in self._datasets.values()]

    def get_dataset(self, dataset_id: str) -> dict[str, Any]:
        return dict(self._stored(self._datasets, dataset_id, "dataset_id"))

    def describe_dataset(self, dataset_id: str) -> dict[str, Any]:
        """Metadata plus per-column summary statistics; no raw rows."""
        meta = self.get_dataset(dataset_id)
        stats = self._operating_summary(dataset_id)
        return {**meta, "summary": stats, "latest_quality_status": (self._quality.get(dataset_id) or {}).get("status")}

    def preview(self, dataset_id: str, offset: int = 0, limit: int = 25, points: int = 400) -> dict[str, Any]:
        self.get_dataset(dataset_id)
        data = self._data(dataset_id)
        stride = max(1, len(data) // points)
        strided = data.iloc[::stride]
        return {"dataset_id": dataset_id, "offset": offset, "rows": _json_rows(data.iloc[offset:offset + limit]),
                "series": {str(c): [None if pd.isna(v) else float(v) for v in strided[c]]
                           for c in data.columns if pd.api.types.is_numeric_dtype(data[c])},
                "series_stride": stride}

    def assess_quality(self, dataset_id: str, **overrides: int | None) -> dict[str, Any]:
        self._require_factory(dataset_id, "Data-quality monitoring")
        from twinie.engine.monitoring.data_quality import DataQualityConfig, TelemetryQualityMonitor

        try:
            config = DataQualityConfig(**{k: v for k, v in overrides.items() if v is not None})
        except ValueError as exc:
            raise ServiceError(f"Invalid data-quality configuration: {exc}") from exc
        data = self._data(dataset_id)
        result = {"dataset_id": dataset_id, **TelemetryQualityMonitor(config).assess(data).to_dict()}
        with self._lock:
            self._quality[dataset_id] = result
        return result

    def latest_quality(self, dataset_id: str) -> dict[str, Any]:
        return self._stored(self._quality, dataset_id, "data-quality assessment for dataset_id")

    def assess_regime(self, dataset_id: str, reference_start: int, reference_end: int, current_start: int,
                      current_end: int, columns: list[str] | None = None, **overrides: Any) -> dict[str, Any]:
        self._require_factory(dataset_id, "Regime monitoring")
        data = self._data(dataset_id)
        if any(b < 0 for b in (reference_start, reference_end, current_start, current_end)):
            raise ServiceError("Window boundaries must be non-negative row positions.")
        if reference_start >= reference_end:
            raise ServiceError("Reference window must be non-empty with start < end.")
        if current_start >= current_end:
            raise ServiceError("Current window must be non-empty with start < end.")
        if reference_end > len(data) or current_end > len(data):
            raise ServiceError(f"Window boundaries must be within dataset row positions [0, {len(data)}].")
        if not (reference_end <= current_start or current_end <= reference_start):
            raise ServiceError("Reference and current windows must not overlap.")
        from twinie.engine.monitoring.regime_monitor import RegimeMonitor, RegimeMonitorConfig

        cfg = {k: v for k, v in overrides.items() if v is not None}
        if columns is not None:
            cfg["columns"] = tuple(columns)
        try:
            config = RegimeMonitorConfig(**cfg)
        except ValueError as exc:
            raise ServiceError(f"Invalid regime-monitor configuration: {exc}") from exc
        reference, current = data.iloc[reference_start:reference_end], data.iloc[current_start:current_end]
        result = {
            "dataset_id": dataset_id,
            "reference_window": {"start": reference_start, "end": reference_end, "row_count": len(reference)},
            "current_window": {"start": current_start, "end": current_end, "row_count": len(current)},
            "report": RegimeMonitor(config).assess(reference, current).to_dict(),
        }
        with self._lock:
            self._regime[dataset_id] = result
        return result

    def latest_regime(self, dataset_id: str) -> dict[str, Any]:
        return self._stored(self._regime, dataset_id, "regime assessment for dataset_id")

    def _require_factory(self, dataset_id: str, what: str) -> None:
        if (self._datasets.get(dataset_id) or {}).get("schema_kind") == "generic":  # unknown ids fail later, as before
            raise ServiceError(f"{what} is available only for the factory telemetry schema; this dataset was loaded as a "
                               "generic dataset. Use discovery, model, identification and estimation directly.")

    # ------------------------------------------------------------------ routing and discovery
    def route(self, dataset_id: str, setpoints_exogenous_confirmed: bool = False,
              treatment: str | None = None, outcome: str | None = None) -> dict[str, Any]:
        """Adaptive routing decision (twinie.intelligence.adaptive), stored write-once. Runs nothing."""
        self._require_factory(dataset_id, "Adaptive routing")
        meta = self.get_dataset(dataset_id)
        for v in (treatment, outcome):
            if v is not None and v not in meta["columns"]:
                raise ServiceError(f"Variable {v!r} is not a column of dataset {dataset_id!r}.")
        data = self._data(dataset_id)
        parent = meta["parent_dataset_id"]
        quality = self._quality.get(dataset_id) or {}
        failure = None
        if "failure" in data.columns:
            f = data["failure"].dropna()
            failure = (int((f == 1).sum()), int((f == 0).sum()))
        inputs = RoutingInputs(
            columns=meta["columns"], n_rows=meta["row_count"], complete_rows=int(len(data.dropna())),
            failure_counts=failure, synthetic=bool(meta["synthetic"]), data_quality_status=quality.get("status"),
            data_quality_issues=[i.get("message", str(i)) for i in quality.get("issues", [])][:5],
            regime=regime_fit(meta, self._regime.get(dataset_id), self._regime.get(parent) if parent else None),
            setpoints_exogenous_confirmed=bool(setpoints_exogenous_confirmed), treatment=treatment, outcome=outcome,
            dataset_fingerprint=meta["dataset_fingerprint"],
            previous_outcomes=[e for e in self.routing_events.list()
                               if e.get("kind") == "outcome" and e.get("integrity") != "mismatch"
                               and e.get("dataset_fingerprint") == meta["dataset_fingerprint"]])
        decision = decide(inputs, self._routing_memory(dataset_id, meta["columns"], treatment, outcome))
        record = self.routing_decisions.add({"decision_id": f"rd_{uuid.uuid4().hex[:12]}", "created_at": _now_us(),
                                             "dataset_id": dataset_id, **decision})
        return self._decision_view(record)

    def _routing_memory(self, dataset_id: str, columns: list[str], treatment: str | None,
                        outcome: str | None) -> dict[str, Any]:
        """Relevant memory as context for a routing decision. Read-only; a failure becomes a note."""
        try:
            self._sync_memory()
            current = self._current_regime(dataset_id)
            views = (self.memory.search(treatment, outcome, None, current, None, 10) if treatment or outcome
                     else self.memory.search(None, None, columns, current, None, 10))
            ids = {v.claim_id for v in views}
            return {"note": "Advisory context. Earlier findings are not evidence that a configuration is reliable "
                            "and never change the recommendation.",
                    "claims": [{"claim_id": v.claim_id, "treatment": v.treatment, "outcome": v.outcome,
                                "status": v.status, "evidence": len(v.evidence),
                                "configurations_used": sorted({f"{e.algorithm}/{e.ci_test}"
                                                               + (" + tiers" if e.setpoint_exogeneity_assumed else "")
                                                               for e in v.evidence}),
                                "different_regime_evidence": sum(r.verdict == "different"
                                                                 for r in v.regime_vs_current.values()),
                                "caveats": sorted({c for e in v.evidence for c in e.known_caveats})}
                               for v in views],
                    "contradictions": [c.model_dump(mode="json") for c in self.memory.contradictions()
                                       if c.claim_id in ids],
                    "error": None}
        except Exception as exc:  # noqa: BLE001 - memory must never break routing
            log.exception("Causal memory context for routing failed")
            return {"claims": [], "contradictions": [], "error": f"{type(exc).__name__}: {exc}"}

    def _decision_view(self, record: dict[str, Any], all_events: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        all_events = self.routing_events.list() if all_events is None else all_events
        events = sorted((e for e in all_events if e.get("decision_id") == record["decision_id"]),
                        key=lambda e: e["created_at"])
        return {**record, "acceptances": [e for e in events if e["kind"] == "accepted"],
                "outcomes": [e for e in events if e["kind"] == "outcome"],
                "accepted": any(e["kind"] == "accepted" for e in events)}

    def get_routing_decision(self, decision_id: str) -> dict[str, Any]:
        record = self.routing_decisions.get(decision_id)
        if record is None:
            raise ServiceError(f"Unknown decision_id {decision_id!r}.", "not_found")
        return self._decision_view(record)

    def list_routing_decisions(self, dataset_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        if not 1 <= limit <= 200:
            raise ServiceError("limit must be between 1 and 200.")
        records = [r for r in self.routing_decisions.list() if dataset_id is None or r["dataset_id"] == dataset_id]
        events = self.routing_events.list()
        return [self._decision_view(r, events) for r in records[:limit]]

    def accept_routing_decision(self, decision_id: str, acknowledge_setpoint_exogeneity: bool = False) -> dict[str, Any]:
        """A person accepts a recommendation. Appended; discovery still needs its own explicit acknowledgement."""
        view = self.get_routing_decision(decision_id)
        if view.get("integrity") == "mismatch":
            raise ServiceError("This routing decision failed its integrity check and cannot be accepted.")
        if view["status"] != "recommended" or not view["selected"]:
            raise ServiceError(f"Decision {decision_id} has no recommendation to accept (status {view['status']}).")
        if view["selected"]["enforce_setpoint_tiers"] and not acknowledge_setpoint_exogeneity:
            raise ServiceError("The recommended configuration " + EXOGENEITY_ACK_MESSAGE)
        self.routing_events.add({"event_id": f"re_{uuid.uuid4().hex[:12]}", "created_at": _now_us(), "kind": "accepted",
                                 "decision_id": decision_id, "config": view["selected"],
                                 "acknowledged_setpoint_exogeneity": bool(acknowledge_setpoint_exogeneity),
                                 "sufficiently_supported": view["sufficiently_supported"]})
        return self.get_routing_decision(decision_id)

    def discover(self, dataset_id: str, config: dict[str, Any] | None = None,
                 acknowledge_setpoint_exogeneity: bool = False, routing_decision_id: str | None = None,
                 fresh: bool = False, known_boundary_positions: list[int] | None = None) -> dict[str, Any]:
        """Run discovery. `config` holds DiscoveryConfig overrides; omitted keys keep the engine defaults.

        `known_boundary_positions` are caller-supplied regime boundaries as row offsets into this dataset (for a
        window dataset, offsets within the window). They are attached to the report as evidence and never change it.

        With routing_decision_id (an accepted decision for this dataset) the run's outcome is recorded against it.
        The decision never changes the configuration that runs.
        """
        decision = None
        if routing_decision_id is not None:
            decision = self.get_routing_decision(routing_decision_id)
            if decision["dataset_id"] != dataset_id:
                raise ServiceError(f"Routing decision {routing_decision_id} was made for another dataset.")
            if not decision["accepted"]:
                raise ServiceError(f"Routing decision {routing_decision_id} has not been accepted.")
        try:
            cfg = DiscoveryConfig(**{k: v for k, v in (config or {}).items() if v is not None})
        except (TypeError, ValueError) as exc:
            raise ServiceError(f"Invalid discovery configuration: {exc}") from exc
        if cfg.enforce_setpoint_tiers and not acknowledge_setpoint_exogeneity:
            raise ServiceError(EXOGENEITY_ACK_MESSAGE)
        data = self._data(dataset_id)
        meta = self._datasets.get(dataset_id) or {}
        generic = meta.get("schema_kind") == "generic"
        exo: tuple[str, ...] = ()
        if generic and cfg.enforce_setpoint_tiers:  # the exogenous set comes only from a user-confirmed specification
            exo = self.context.confirmed_exogenous(dataset_id)
            if not exo:
                raise ServiceError("This generic dataset has no confirmed exogenous variables: declare them in its "
                                   "specification (background kind 'exogenous' with confirmed_by) to use tiers.")
        # Only a window carries a regime label; a dataset's own label (e.g. "simulator seed=42") is not a regime.
        regime_label = meta.get("label") if meta.get("source") == "window" else None
        key = json.dumps([dataset_id, asdict(cfg), regime_label, known_boundary_positions, list(exo)], sort_keys=True, default=str)
        with self._lock:
            cached = self._report_cache.get(key)
        fresh = fresh or getattr(self._tls, "fresh", False)
        self._tls.cache_hit = False
        if cached is not None and not fresh:  # fresh=True is for replay re-execution: really recompute
            self._record_route_outcome(decision, self._reports[cached])
            self._tls.cache_hit = True  # per-thread note for the execution record; the public result is unchanged
            return self._reports[cached]
        from twinie.engine.discovery.engine import CausalDiscoveryEngine

        try:
            report = CausalDiscoveryEngine(cfg, columns=tuple(map(str, data.columns)) if generic else None,
                                         exogenous=exo).discover(
                data, regime_label=regime_label, known_boundary_positions=known_boundary_positions)
        except ValueError as exc:
            raise ServiceError(f"Discovery validation failed: {exc}") from exc
        report_id = self.registry.register_report(report, dataset_id=dataset_id)
        result = {"dataset_id": dataset_id, "report_id": report_id, "config": asdict(cfg),
                  "setpoint_exogeneity_assumed": cfg.enforce_setpoint_tiers, "report": report.to_dict(),
                  "created_at": _now()}
        with self._lock:
            self._reports[report_id] = result
            self._report_cache[key] = report_id
        self._record_route_outcome(decision, result)
        return result

    def _record_route_outcome(self, decision: dict[str, Any] | None, result: dict[str, Any]) -> None:
        if decision is None:
            return
        try:  # the discovery already ran; failing to log its outcome must not fail it
            self.routing_events.add({
                "event_id": f"re_{uuid.uuid4().hex[:12]}", "created_at": _now_us(), "kind": "outcome",
                "decision_id": decision["decision_id"], "report_id": result["report_id"],
                "dataset_fingerprint": (self._datasets.get(result["dataset_id"]) or {}).get("dataset_fingerprint"),
                "config": result["config"], "followed": result["config"] == decision["selected"],
                "discovery_status": result["report"]["status"], "reason": result["report"].get("reason"),
                "edges": len(result["report"]["edges"])})
        except Exception:  # noqa: BLE001
            log.exception("Could not record the routing outcome for %s", decision["decision_id"])

    def list_reports(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._reports.values())

    def get_report(self, report_id: str) -> dict[str, Any]:
        return self._stored(self._reports, report_id, "report_id")

    # ------------------------------------------------------------------ SCM, identification, estimation
    def build_model(self, dataset_id: str, report_id: str, dataset_version: str | None = None,
                    assumed_exogenous_roots: list[str] | None = None) -> dict[str, Any]:
        data = self._data(dataset_id)
        report = self._report(report_id, dataset_id)
        from twinie.engine.causal_model.builder import SCMBuilder

        try:
            scm = SCMBuilder().fit(data, report, dataset_version=dataset_version,
                                   assumed_exogenous_roots=tuple(assumed_exogenous_roots or ()))
        except ValueError as exc:
            raise ServiceError(f"Unable to build PartialSCM: {exc}") from exc
        try:
            model_id = self.registry.register_scm(scm, dataset_id=dataset_id, report_id=report_id)
        except (KeyError, ValueError) as exc:
            raise ServiceError(f"Unable to register PartialSCM: {exc}") from exc
        return {"dataset_id": dataset_id, "report_id": report_id, "model_id": model_id, "scm": scm.to_dict()}

    def graph(self, dataset_id: str, report_id: str, model_id: str) -> dict[str, Any]:
        self._data(dataset_id)
        report = self._report(report_id, dataset_id)
        scm = self._scm(model_id, dataset_id, report_id)
        return {"dataset_id": dataset_id, "report_id": report_id, "model_id": model_id,
                "report": report.to_dict(), "scm": scm.to_dict()}

    def identify(self, dataset_id: str, report_id: str, model_id: str, treatment: str, outcome: str) -> dict[str, Any]:
        self._data(dataset_id)
        report = self._report(report_id, dataset_id)
        scm = self._scm(model_id, dataset_id, report_id)
        if treatment == outcome:
            raise ServiceError("treatment and outcome must be distinct variables.")
        unknown = [v for v in (treatment, outcome) if v not in report.variables]
        if unknown:
            raise ServiceError(f"Unknown treatment/outcome variable(s) in report: {unknown}.")
        from twinie.engine.identification.identifier import InterventionIdentifier

        try:
            result = InterventionIdentifier().identify(scm, report, treatment, outcome)
        except ValueError as exc:
            raise ServiceError(f"Intervention identification failed: {exc}") from exc
        try:
            identification_id = self.registry.register_identification(result, model_id=model_id, report_id=report_id)
        except (KeyError, ValueError) as exc:
            raise ServiceError(f"Unable to register intervention identification: {exc}") from exc
        out = {"dataset_id": dataset_id, "report_id": report_id, "model_id": model_id,
               "identification_id": identification_id, "identification": result.to_dict()}
        with self._lock:
            self._identifications[identification_id] = out
        return {**out, "memory_context": self._memory_context(out, None)}

    def estimate(self, dataset_id: str, report_id: str, model_id: str, identification_id: str, target_value: float,
                 baseline_value: float | None = None, single_regime_confirmed: bool = False,
                 temporal_continuity_confirmed: bool = False) -> dict[str, Any]:
        data = self._data(dataset_id)
        self._report(report_id, dataset_id)
        scm = self._scm(model_id, dataset_id, report_id)
        try:
            identification = self.registry.get_identification(
                identification_id, model_id=model_id, report_id=report_id, dataset_id=dataset_id)
        except KeyError as exc:
            raise ServiceError(f"Unknown identification_id {identification_id!r}.", "not_found") from exc
        except ValueError as exc:
            raise ServiceError(
                f"Invalid identification_id {identification_id!r} for the supplied lineage: {exc}") from exc
        from twinie.engine.estimation.estimator import CausalEffectEstimator

        try:
            est = CausalEffectEstimator().estimate(
                data, identification, scm, target_value=target_value, baseline_value=baseline_value,
                single_regime_confirmed=single_regime_confirmed,
                temporal_continuity_confirmed=temporal_continuity_confirmed).to_dict()
        except ValueError as exc:
            raise ServiceError(f"Unable to estimate causal effect: {exc}") from exc
        cfg = (self._reports.get(report_id) or {}).get("config") or {}
        source = self._datasets.get(dataset_id)
        if source is None or est["status"] != "ESTIMATED" or est["ci_lower"] is None or est["ci_upper"] is None:
            est["evidence_class"] = EvidenceClass.UNSUPPORTED_EFFECT
        elif source["synthetic"]:
            est["evidence_class"] = EvidenceClass.SIMULATOR_ONLY
        else:
            est["evidence_class"] = EvidenceClass.OBSERVATIONALLY_IDENTIFIED
        caveats = known_estimate_caveats(
            treatment=est["treatment"], enforce_setpoint_tiers=bool(cfg.get("enforce_setpoint_tiers")),
            ci_test=str(cfg.get("ci_test", ""))) if est["status"] == "ESTIMATED" else []
        out = {"estimate_id": f"est_{uuid.uuid4().hex[:12]}", "dataset_id": dataset_id, "report_id": report_id,
               "model_id": model_id, "identification_id": identification_id, "estimate": est,
               "known_caveats": caveats, "created_at": _now()}
        with self._lock:
            self._estimates[out["estimate_id"]] = out
        return {**out, "memory_context": self._memory_context(self._identifications.get(identification_id), out)}

    def fit_counterfactual(self, estimate_id: str, reference_row: int,
                           assumptions_confirmed: bool = False) -> dict[str, Any]:
        """Evaluate an observed-row scenario and save its fit lineage."""
        from twinie.engine.causal_model.counterfactual import fit_counterfactual

        registered = self._stored(self._estimates, estimate_id, "estimate_id")
        if type(reference_row) is not int or type(assumptions_confirmed) is not bool:
            raise ServiceError("reference_row must be an integer and assumptions_confirmed a boolean.")
        dataset = self.get_dataset(registered["dataset_id"])
        identification = self._stored(self._identifications, registered["identification_id"], "identification_id")["identification"]
        result = fit_counterfactual(
            self._data(dataset["dataset_id"]), registered["estimate"], reference_row,
            assumptions_confirmed=assumptions_confirmed,
            implied_null=identification["implied_null_effect"], identification_status=identification["status"],
        )
        return self.counterfactuals.add({
            **result, "counterfactual_id": f"cf_{uuid.uuid4().hex[:12]}", "created_at": _now(),
            "dataset_id": dataset["dataset_id"], "dataset_fingerprint": dataset["dataset_fingerprint"],
            "synthetic": dataset["synthetic"], "estimate_id": estimate_id,
            "assumptions_confirmed": assumptions_confirmed,
            **{key: registered[key] for key in ("model_id", "report_id", "identification_id")},
            "identification_assumptions": identification["assumptions"],
            "fitting_data": {key: dataset[key] for key in ("source", "row_count", "parent_dataset_id", "window")},
        })

    def get_counterfactual(self, counterfactual_id: str) -> dict[str, Any]:
        record = self.counterfactuals.get(counterfactual_id)
        if record is None:
            raise ServiceError(f"Unknown counterfactual_id {counterfactual_id!r}.", "not_found")
        if record["integrity"] != "ok":
            raise ServiceError("The stored counterfactual failed integrity verification.")
        return record

    # ------------------------------------------------------------------ investigations
    def save_investigation(self, title: str, dataset_id: str, report_id: str, model_id: str,
                           identification_id: str, estimate_id: str | None = None,
                           notes: str | None = None, execution_run_id: str | None = None) -> dict[str, Any]:
        if not title or len(title) > 120:
            raise ServiceError("title must be 1-120 characters.")
        if notes is not None and len(notes) > 2000:
            raise ServiceError("notes must be at most 2000 characters.")
        ds = self.get_dataset(dataset_id)
        rep = self.get_report(report_id)
        ident = self._stored(self._identifications, identification_id, "identification_id")
        est = self._stored(self._estimates, estimate_id, "estimate_id") if estimate_id else None
        chain = [(rep["dataset_id"], dataset_id), (ident["report_id"], report_id), (ident["model_id"], model_id)]
        if est is not None:
            chain.append((est["identification_id"], identification_id))
        if any(a != b for a, b in chain):
            raise ServiceError("Artifact lineage does not match: dataset, report, model, "
                               "identification and estimate must come from one analysis chain.")
        scm = self._scm(model_id, dataset_id, report_id)
        parent = ds["parent_dataset_id"]
        spec = self.context.get_specification(dataset_id)
        i = ident["identification"]
        record = {
            "investigation_id": f"inv_{uuid.uuid4().hex[:12]}", "title": title, "notes": notes, "created_at": _now(),
            "dataset_id": dataset_id, "report_id": report_id, "model_id": model_id,
            "identification_id": identification_id, "estimate_id": estimate_id,
            "treatment": i["treatment"], "outcome": i["outcome"], "identification_status": i["status"],
            "estimate_status": est["estimate"]["status"] if est else None,
            "evidence_class": est["estimate"].get("evidence_class") if est else None,
            "ci_test": rep["config"]["ci_test"], "setpoint_exogeneity_assumed": rep["setpoint_exogeneity_assumed"],
            "dataset": ds, "discovery": rep, "scm": scm.to_dict(), "identification": i, "estimate": est,
            "dataset_label": ds.get("label"),
            "parent_dataset_label": self.get_dataset(parent).get("label") if parent else None,
            "process_context": spec["spec"]["name"] if spec else None,
            "dataset_spec_id": spec["spec_id"] if spec else None,
            "data_quality": self._quality.get(dataset_id) or (self._quality.get(parent) if parent else None),
            "regime": self._regime.get(dataset_id) or (self._regime.get(parent) if parent else None),
            **({"execution_run_id": execution_run_id} if execution_run_id is not None else {}),
        }
        saved = self.investigations.add(record)
        try:  # the investigation is already saved; a memory failure must not undo or fail that
            self.memory.register(saved, operating_summary=self._operating_summary(dataset_id))
        except Exception:  # noqa: BLE001
            log.exception("Causal memory could not register investigation %s", saved["investigation_id"])
        return saved

    def get_investigation(self, investigation_id: str) -> dict[str, Any]:
        record = self.investigations.get(investigation_id)
        if record is None:
            raise ServiceError(f"Unknown investigation_id {investigation_id!r}.", "not_found")
        return record

    def list_investigations(self, query: str | None = None) -> list[dict[str, Any]]:
        """Search saved metadata only, then return the same summary to REST and MCP."""
        if query is not None and len(query) > 200:
            raise ServiceError("Investigation search is limited to 200 characters.")
        terms = (query or "").casefold().split()
        results = []
        for record in self.investigations.list():
            summary = investigation_summary(record)
            columns = (record.get("dataset") or {}).get("columns") or []
            fields = (*summary.values(), *columns, record.get("notes"))
            searchable = " ".join(str(field).casefold() for field in fields if field is not None)
            if all(term in searchable for term in terms):
                results.append(summary)
        return results

    def compare_investigations(self, investigation_a: str, investigation_b: str) -> dict[str, Any]:
        """Side-by-side differences of two saved investigations. Descriptive only: no statistical test."""
        a, b = self.get_investigation(investigation_a), self.get_investigation(investigation_b)
        ca, cb = a["discovery"]["config"], b["discovery"]["config"]
        ea = {tuple(e[::2]): e for e in canonical_edges(_edges(a))}
        eb = {tuple(e[::2]): e for e in canonical_edges(_edges(b))}

        def est(x: dict) -> dict | None:
            e = (x.get("estimate") or {}).get("estimate")
            return None if e is None else {k: e[k] for k in ("status", "estimated_effect", "ci_lower", "ci_upper",
                                                              "target_value", "baseline_value", "adjustment_set")}

        return {
            "investigations": [investigation_a, investigation_b],
            "same_question": (a["treatment"], a["outcome"]) == (b["treatment"], b["outcome"]),
            "same_data": a["dataset"]["dataset_fingerprint"] == b["dataset"]["dataset_fingerprint"],
            "same_model": a["model_id"] == b["model_id"],
            "questions": [f"{a['treatment']} -> {a['outcome']}", f"{b['treatment']} -> {b['outcome']}"],
            "config_differences": {k: [ca.get(k), cb.get(k)] for k in sorted(set(ca) | set(cb)) if ca.get(k) != cb.get(k)},
            "edges_only_in_a": [ea[k] for k in sorted(ea.keys() - eb.keys())],
            "edges_only_in_b": [eb[k] for k in sorted(eb.keys() - ea.keys())],
            "endpoint_mark_changes": [[ea[k], eb[k]] for k in sorted(ea.keys() & eb.keys()) if ea[k] != eb[k]],
            "identification_status": [a["identification_status"], b["identification_status"]],
            "adjustment_sets": [a["identification"]["adjustment_set"], b["identification"]["adjustment_set"]],
            "estimates": [est(a), est(b)],
            "setpoint_exogeneity_assumed": [a["setpoint_exogeneity_assumed"], b["setpoint_exogeneity_assumed"]],
            "integrity": [a.get("integrity"), b.get("integrity")],
            "notes": ["Descriptive comparison only: no statistical test of differences between estimates is performed.",
                      "Estimates from different data, windows or assumptions are not directly comparable."],
        }

    # ------------------------------------------------------------------ unified investigation
    def investigate(self, dataset_id: str, treatment: str, outcome: str, **options: Any) -> dict[str, Any]:
        """Run the whole pipeline for one question and persist one result (see application/workflow.py)."""
        from twinie.application.workflow import run_investigation

        self._require_factory(dataset_id, "The unified investigation")
        return run_investigation(self, dataset_id, treatment, outcome, **options)

    def get_experiment(self, experiment_id: str) -> dict[str, Any]:
        rec = self.experiments.get(experiment_id)
        if rec is None:
            raise ServiceError(f"Unknown experiment_id {experiment_id!r}.", "not_found")
        return rec

    def list_experiments(self, limit: int = 50) -> list[dict[str, Any]]:
        if not 1 <= limit <= 200:
            raise ServiceError("limit must be between 1 and 200.")
        return [{k: r.get(k) for k in ("experiment_id", "created_at", "mode", "run_id", "other_run_id")}
                for r in self.experiments.list()[:limit]]

    @contextmanager
    def fresh_discovery(self) -> Iterator[None]:
        """Within this block (this thread only) discovery recomputes instead of using the seeded cache."""
        self._tls.fresh = True
        try:
            yield
        finally:
            self._tls.fresh = False

    # ------------------------------------------------------------------ live execution (process-local)
    _MAX_LIVE_RUNS = 2

    def start_execution(self, dataset_id: str, treatment: str, outcome: str, *,
                        output_context: Callable[[], ContextManager[Any]] | None = None,
                        **options: Any) -> dict[str, Any]:
        """Start the unified investigation in a background thread and return at once with its run_id.
        (Factory schema only.)

        Progress is the recorder's real stage events; a client reads them with get_execution / execution_events.
        Process-local: runs do not survive an API restart (see docs). Cancellation is not offered because the
        engine calls cannot be interrupted safely.
        """
        from twinie.application.execution import ExecutionRecorder
        from twinie.application.workflow import WORKFLOW, run_investigation, validate_request

        self._require_factory(dataset_id, "The unified investigation")
        meta, _ = validate_request(self, dataset_id, treatment, outcome, routing_decision_id=options.get("routing_decision_id"),
                                   diagnostic_controls=options.get("diagnostic_controls"),
                                   diagnostic_windows=options.get("diagnostic_windows"), title=options.get("title"),
                                   engineer_graph_id=options.get("engineer_graph_id"))
        with self._lock:  # check and register together, or two requests could both pass the limit
            live = sum(1 for r in self.executions.list() if r["overall_status"] == "RUNNING")
            if live >= self._MAX_LIVE_RUNS:
                raise ServiceError(f"{live} investigations are already running; wait for one to finish.", "busy")
            rec = ExecutionRecorder(None, dataset_id, treatment, outcome, meta.get("dataset_fingerprint"),
                                    workflow_version=WORKFLOW, registry=self.executions)

        def work() -> None:
            try:
                with output_context() if output_context is not None else nullcontext():
                    run_investigation(self, dataset_id, treatment, outcome, recorder=rec, **options)
            except Exception as exc:  # noqa: BLE001 - recorded on the run, the thread must not die silently
                log.exception("Background investigation %s failed", rec.run_id)
                rec.finish("failed", f"{type(exc).__name__}: {exc}")

        threading.Thread(target=work, name=f"twinie-{rec.run_id}", daemon=True).start()
        return {"run_id": rec.run_id, "status": "RUNNING"}

    def get_execution(self, run_id: str) -> dict[str, Any]:
        rec = self.executions.get(run_id)
        if rec is None:
            raise ServiceError(f"Unknown run_id {run_id!r}.", "not_found")
        return rec

    def execution_events(self, run_id: str, after: int = 0) -> list[dict[str, Any]]:
        ev = self.executions.events(run_id, after)
        if ev is None:
            raise ServiceError(f"Unknown run_id {run_id!r}.", "not_found")
        return ev

    def list_executions(self, limit: int = 50) -> list[dict[str, Any]]:
        if not 1 <= limit <= 200:
            raise ServiceError("limit must be between 1 and 200.")
        slim = ("run_id", "dataset_id", "treatment", "outcome", "started_at", "finished_at", "duration_ms", "overall_status",
                "headline", "configuration_fingerprint", "dataset_fingerprint")
        return [{k: r.get(k) for k in slim} for r in self.executions.list()[:limit]]

    def get_investigation_run(self, run_id: str) -> dict[str, Any]:
        record = self.investigation_runs.get(run_id)
        if record is None:
            raise ServiceError(f"Unknown run_id {run_id!r}.", "not_found")
        return record

    def list_investigation_runs(self, dataset_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        if not 1 <= limit <= 200:
            raise ServiceError("limit must be between 1 and 200.")
        runs = [r for r in self.investigation_runs.list() if dataset_id is None or r["dataset_id"] == dataset_id]
        return [{k: r.get(k) for k in ("run_id", "created_at", "title", "dataset_id", "treatment", "outcome",
                                       "status", "headline", "investigation_id", "integrity")} for r in runs[:limit]]

    # ------------------------------------------------------------------ causal memory (advisory)
    def _operating_summary(self, dataset_id: str) -> dict[str, Any]:
        """Per-column summary statistics of a registered dataset (no raw rows)."""
        data = self._data(dataset_id)
        stats = {}
        for c in data.columns:
            col = data[c]
            if pd.api.types.is_numeric_dtype(col):
                stats[str(c)] = {"count": int(col.count()), "missing": int(col.isna().sum()),
                                 "mean": _finite(col.mean()), "std": _finite(col.std()),
                                 "min": _finite(col.min()), "max": _finite(col.max())}
        return stats

    def _current_regime(self, dataset_id: str) -> RegimeMetadata:
        meta = self._datasets.get(dataset_id) or {}  # absent for frames registered straight into the registry
        parent = meta.get("parent_dataset_id")
        reg = (self._regime.get(dataset_id) or (self._regime.get(parent) if parent else None) or {}).get("report") or {}
        return RegimeMetadata(regime_label=meta.get("label") if meta.get("source") == "window" else None,
                              window=meta.get("window"), parent_dataset_id=parent, synthetic=meta.get("synthetic"),
                              regime_assessment_status=reg.get("status"),
                              regime_affected_variables=list(reg.get("affected_variables") or []),
                              operating_summary=self._operating_summary(dataset_id))

    def _memory_context(self, ident: dict[str, Any] | None, est: dict[str, Any] | None) -> dict[str, Any]:
        """History for a live result. Read-only and advisory; on any failure returns an error note instead."""
        try:
            if ident is None:
                raise LookupError("identification is not in this session")
            ds_id, rep_id = ident["dataset_id"], ident["report_id"]
            rep, i = self._reports.get(rep_id) or {}, ident["identification"]
            current = {"investigation_id": "current", "created_at": _now(), "dataset_id": ds_id, "report_id": rep_id,
                       "model_id": ident["model_id"], "treatment": i["treatment"], "outcome": i["outcome"],
                       "identification_status": i["status"], "identification": i, "estimate": est, "discovery": rep,
                       "ci_test": (rep.get("config") or {}).get("ci_test"),
                       "setpoint_exogeneity_assumed": rep.get("setpoint_exogeneity_assumed"),
                       "dataset": self._datasets.get(ds_id) or {}, "integrity": "ok"}
            regime = self._current_regime(ds_id)
            finding = extract_evidence(current, regime.operating_summary)
            finding.regime = regime
            self._sync_memory()
            ctx = self.memory.context(i["treatment"], i["outcome"], regime, finding)
        except Exception as exc:  # noqa: BLE001 - memory must never break an ordinary analysis
            log.exception("Causal memory context failed")
            ctx = MemoryContext(error=f"Causal memory unavailable: {type(exc).__name__}: {exc}")
        return ctx.model_dump(mode="json")

    def _sync_memory(self) -> dict[str, Any]:
        """Bring evidence up to date with saved investigations (older records and the other process's saves)."""
        return self.memory.sync(self.investigations.list()).model_dump()

    def _regime_or_none(self, dataset_id: str | None) -> RegimeMetadata | None:
        return self._current_regime(dataset_id) if dataset_id else None

    def memory_search(self, treatment: str | None = None, outcome: str | None = None,
                      variables: list[str] | None = None, status: str | None = None,
                      dataset_id: str | None = None, limit: int = 50) -> dict[str, Any]:
        if not 1 <= limit <= 200:
            raise ServiceError("limit must be between 1 and 200.")
        if dataset_id:
            self.get_dataset(dataset_id)  # unknown dataset -> not_found, not a silent "unknown regime"
        current = self._regime_or_none(dataset_id)
        sync = self._sync_memory()
        claims = self.memory.search(treatment, outcome, variables, current, status, limit)
        return {"claims": [c.model_dump(mode="json") for c in claims], "sync": sync,
                "compared_with_dataset": dataset_id}

    def memory_claim(self, claim_id: str, dataset_id: str | None = None) -> dict[str, Any]:
        if dataset_id:
            self.get_dataset(dataset_id)
        current = self._regime_or_none(dataset_id)
        self._sync_memory()
        try:
            return self.memory.claim(claim_id, current).model_dump(mode="json")
        except KeyError as exc:
            raise ServiceError(f"Unknown claim_id {claim_id!r}.", "not_found") from exc

    def memory_evidence(self, claim_id: str | None = None) -> list[dict[str, Any]]:
        self._sync_memory()
        return [e.model_dump(mode="json") for e in self.memory.evidence(claim_id)]

    def memory_contradictions(self) -> list[dict[str, Any]]:
        self._sync_memory()
        return [c.model_dump(mode="json") for c in self.memory.contradictions()]

    def review_claim(self, claim_id: str, status: str, reason: str) -> dict[str, Any]:
        """Record a person's decision that a claim is superseded or invalidated. Appended; nothing is overwritten."""
        if status not in ("superseded", "invalidated"):
            raise ServiceError("status must be 'superseded' or 'invalidated'; other statuses follow from the evidence.")
        if not reason or not reason.strip() or len(reason) > 2000:
            raise ServiceError("reason must be 1-2000 characters.")
        self._sync_memory()
        try:
            self.memory.review(claim_id, status, reason)  # type: ignore[arg-type]
        except KeyError as exc:
            raise ServiceError(f"Unknown claim_id {claim_id!r}.", "not_found") from exc
        return self.memory_claim(claim_id)

    def health(self) -> dict[str, Any]:
        return {"datasets": len(self._datasets), "investigations": len(self.investigations),
                "investigation_runs": len(self.investigation_runs)}


def _edges(record: dict[str, Any]):
    from twinie.engine.discovery.models import DiscoveredEdge

    return [DiscoveredEdge(**e) for e in record["discovery"]["report"]["edges"]]
