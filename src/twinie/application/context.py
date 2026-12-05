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

import hashlib

import pandas as pd
from pydantic import ValidationError

from twinie.application.investigations import InvestigationStore
from twinie.context.conditional_prediction import predict_conditional_intervention
from twinie.context.engineer_graph import (
    EngineerDeclaredDAG,
    EngineerDeclaredEdge,
    validate_engineer_dag_compatibility,
)
from twinie.context.events import KINDS, align_to_rows, align_to_times, events_from_csv, normalize_events
from twinie.context.recommend import POLICY, SIM_METRIC, Constraints, Goal, finite, meets, screen, select
from twinie.context.snapshots import compare_snapshots
from twinie.context.spec import SPEC_VERSION, DatasetSpec, assess_capabilities, check_against_frame
from twinie.engine.evidence import EvidenceClass

if TYPE_CHECKING:
    from twinie.application.service import TwinieService


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ContextService:
    def __init__(self, service: "TwinieService", root: Path) -> None:
        self.s = service
        self.specs = InvestigationStore(root / "specs", "spec", "spec_id")
        self.row_times: dict[str, pd.DatetimeIndex] = {}  # session only: reload the CSV with its time column after a restart
        self.events = InvestigationStore(root / "events", "evt", "event_set_id")
        self.snapshots = InvestigationStore(root / "snapshots", "snap", "snapshot_id")
        self.stabilities = InvestigationStore(root / "snapshots" / "stability", "stab", "stability_id")
        self.recommendations = InvestigationStore(root / "recommendations", "rec", "recommendation_id")
        self.approvals = InvestigationStore(root / "recommendations" / "approvals", "apr", "approval_id")
        self.engineer_graphs = InvestigationStore(root / "engineer_graphs", "eg", "graph_id")
        self.conditional_predictions = InvestigationStore(root / "conditional_predictions", "cp", "prediction_id")

    def _err(self, message: str, kind: str = "invalid"):
        from twinie.application.service import ServiceError

        return ServiceError(message, kind)

    def fingerprint(self, dataset_id: str) -> str:
        """Fingerprint context is keyed on: a window uses its parent's, since it is a slice of the same data."""
        meta = self.s.get_dataset(dataset_id)
        if meta["parent_dataset_id"]:
            meta = self.s.get_dataset(meta["parent_dataset_id"])
        return meta["dataset_fingerprint"]

    # ------------------------------------------------------------------ time axis (from a CSV time column)
    def split_time_column(self, data: pd.DataFrame, column: str, tz: str) -> tuple[pd.DataFrame, pd.DatetimeIndex]:
        """Take the time column out of a frame and return it as strictly increasing UTC timestamps."""
        from zoneinfo import ZoneInfo

        if column not in data.columns:
            raise self._err(f"time_column {column!r} is not a column of the CSV.")
        try:
            t = pd.to_datetime(data[column], errors="raise")
            t = t.dt.tz_localize(ZoneInfo(tz), ambiguous="raise", nonexistent="raise") if t.dt.tz is None else t
            times = pd.DatetimeIndex(t.dt.tz_convert("UTC"))
        except Exception as exc:  # noqa: BLE001 - parse errors vary; all mean "not a usable time column"
            raise self._err(f"time_column {column!r} cannot be read as timestamps in {tz!r} (naive values in an ambiguous "
                            f"or non-existent local time are refused, not guessed): {exc}") from exc
        if times.hasnans or not times.is_monotonic_increasing or times.has_duplicates:
            raise self._err(f"time_column {column!r} must be present on every row and strictly increasing.")
        return data.drop(columns=[column]), times

    def register_time_axis(self, dataset_id: str, times: pd.DatetimeIndex, column: str, tz: str) -> dict[str, Any]:
        gaps = pd.Series(times).diff().dropna().dt.total_seconds()
        median = float(gaps.median()) if len(gaps) else None
        axis = {"source_column": column, "timezone": tz, "start": times[0].isoformat(), "end": times[-1].isoformat(),
                "median_cadence_seconds": median, "regular": bool(len(gaps) and (gaps - median).abs().max() <= 0.01 * median),
                "digest": hashlib.sha256(times.asi8.tobytes()).hexdigest()}
        self.row_times[dataset_id] = times
        with self.s._lock:
            self.s._datasets[dataset_id]["time_axis"] = axis
        return axis

    def times_for(self, dataset_id: str) -> pd.DatetimeIndex | None:
        """Row timestamps for a dataset; a window takes its slice of its parent's."""
        if dataset_id in self.row_times:
            return self.row_times[dataset_id]
        meta = self.s.get_dataset(dataset_id)
        parent, w = meta["parent_dataset_id"], meta["window"]
        t = self.times_for(parent) if parent else None
        return t[w["start"]:w["end"]] if t is not None and w else None

    def time_axis(self, dataset_id: str) -> dict[str, Any] | None:
        meta = self.s.get_dataset(dataset_id)
        return (self.s.get_dataset(meta["parent_dataset_id"]) if meta["parent_dataset_id"] else meta).get("time_axis")

    def confirmed_exogenous(self, dataset_id: str) -> tuple[str, ...]:
        """Variables the specification declares exogenous AND that a named person confirmed. Never inferred."""
        rec = self.get_specification(dataset_id)
        return tuple(dict.fromkeys(b["variables"][0] for b in (rec["spec"]["background"] if rec else [])
                                   if b["kind"] == "exogenous" and b.get("confirmed_by")))

    # ------------------------------------------------------------------ specification
    def attach_specification(self, dataset_id: str, spec: dict[str, Any]) -> dict[str, Any]:
        """Validate a specification against the dataset and save it as the next version. Errors reject it."""
        try:
            parsed = DatasetSpec.model_validate(spec)
        except ValidationError as exc:
            raise self._err("Invalid dataset specification: " + "; ".join(
                f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:8])) from exc
        data = self.s._data(dataset_id)
        check = check_against_frame(parsed, data, self.time_axis(dataset_id))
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
        meta = self.s.get_dataset(dataset_id)
        columns = meta["columns"]
        spec = DatasetSpec.model_validate(record["spec"]) if record else None
        return {"dataset_id": dataset_id, "spec_id": record["spec_id"] if record else None,
                "spec_version": record["spec_version"] if record else None,
                "dataset_fingerprint": self.fingerprint(dataset_id), **assess_capabilities(spec, columns, meta["schema_kind"])}

    # ------------------------------------------------------------------ operational events
    def ingest_events(self, dataset_id: str, events: list[dict[str, Any]], source: str,
                      timezone_name: str | None = None) -> dict[str, Any]:
        """Normalise and save an event set for this dataset. Unusable events are reported, never dropped silently."""
        if not source or len(source) > 200:
            raise self._err("source (where these events came from) is required, up to 200 characters.")
        rec = self.get_specification(dataset_id)
        spec = rec["spec"] if rec else None
        axis = self.time_axis(dataset_id)
        tz = timezone_name or (spec["time"]["timezone"] if spec and spec.get("time") else (axis or {}).get("timezone", "UTC"))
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
            "time_axis_digest": (axis or {}).get("digest"), "kinds_allowed": list(KINDS), **result})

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

    def ingest_events_csv(self, dataset_id: str, raw: bytes, source: str, timezone_name: str | None = None) -> dict[str, Any]:
        try:
            events = events_from_csv(raw)
        except ValueError as exc:
            raise self._err(f"Invalid events CSV: {exc}") from exc
        return self.ingest_events(dataset_id, events, source, timezone_name)

    def align_events(self, dataset_id: str, event_set_id: str) -> dict[str, Any]:
        """Place an event set on the dataset's time axis: its CSV time column if it has one, else a declared row clock."""
        ev = self.get_event_set(event_set_id)
        if ev["dataset_fingerprint"] != self.fingerprint(dataset_id):
            raise self._err("These events were ingested for different data (dataset fingerprint differs).")
        axis = self.time_axis(dataset_id)
        if ev.get("time_axis_digest") != (axis or {}).get("digest"):
            raise self._err("These events were ingested against a different time axis than this dataset has now.")
        rec = self.get_specification(dataset_id)
        base = {"dataset_id": dataset_id, "event_set_id": event_set_id, "spec_id": rec["spec_id"] if rec else None,
                "dataset_fingerprint": ev["dataset_fingerprint"], "rejected_count": len(ev["rejected"]), "duplicate_count": len(ev["duplicates"])}
        times = self.times_for(dataset_id)
        t = rec["spec"].get("time") if rec else None
        if times is not None:
            unc = (t or {}).get("clock_uncertainty_seconds", 0.0)
            return {**base, "time_axis": {"source": "csv_time_column", "column": axis["source_column"], "regular": axis["regular"]},
                    **align_to_times(ev["events"], times, clock_uncertainty=unc)}
        if not t or not t.get("start") or not t.get("cadence_seconds"):
            raise self._err("Alignment needs a time axis: load the CSV with its time column, or attach a specification with a row clock "
                            "(time.start and time.cadence_seconds).")
        meta = self.s.get_dataset(dataset_id)
        out = align_to_rows(ev["events"], start=t["start"], tz=t["timezone"], cadence_seconds=t["cadence_seconds"],
                            clock_uncertainty=t["clock_uncertainty_seconds"], n_rows=meta["row_count"],
                            row_offset=(meta["window"] or {}).get("start", 0))
        return {**base, "row_clock": {k: t[k] for k in ("start", "timezone", "cadence_seconds", "clock_uncertainty_seconds")}, **out}

    # ------------------------------------------------------------------ graph snapshots
    def create_snapshot(self, dataset_id: str, report_id: str, label: str | None = None,
                        investigation_id: str | None = None) -> dict[str, Any]:
        """Freeze a discovery graph with everything needed to judge it later. Append-only: never edited."""
        from importlib.metadata import version

        from twinie import __version__
        from twinie.engine.discovery.config import SETPOINT_COLUMNS

        if label is not None and not 1 <= len(label) <= 120:
            raise self._err("label must be 1-120 characters.")
        meta, rep = self.s.get_dataset(dataset_id), self.s.get_report(report_id)
        if rep["dataset_id"] != dataset_id:
            raise self._err("Artifact lineage does not match: the report was discovered on another dataset.")
        if investigation_id is not None:
            inv = self.s.get_investigation(investigation_id)
            if inv["report_id"] != report_id:
                raise self._err("Artifact lineage does not match: the investigation used another report.")
        r = rep["report"]
        parent = meta["parent_dataset_id"]
        regime = self.s._regime.get(dataset_id) or (self.s._regime.get(parent) if parent else None)
        spec = self.get_specification(dataset_id)
        tiers = bool(r["enforce_setpoint_tiers"])
        edges = [{**e, "provenance": {
            "discovered_by": f"{r['algorithm']} / {r['ci_test']}", "report_id": report_id,
            "orientation_basis": ("setpoint-tier background knowledge may have oriented this edge"
                                  if tiers and {e["source"], e["target"]} & set(r.get("exogenous_variables") or SETPOINT_COLUMNS)
                                  else "discovered; endpoint marks are not independent proof of causal direction")}}
                 for e in r["edges"]]
        return self.snapshots.add({
            "snapshot_id": f"snap_{uuid.uuid4().hex[:12]}", "created_at": _now(), "label": label,
            "dataset_id": dataset_id, "report_id": report_id, "investigation_id": investigation_id,
            "dataset_fingerprint": meta["dataset_fingerprint"], "lineage_fingerprint": self.fingerprint(dataset_id),
            "spec_id": spec["spec_id"] if spec else None, "spec_version": spec["spec_version"] if spec else None,
            "discovery_config": rep["config"], "exogenous_variables": r.get("exogenous_variables", []),
            "algorithm": {"name": r["algorithm"], "ci_test": r["ci_test"], "twinie": __version__,
                          "causal_learn": version("causal-learn")},
            "regime": {"label": r["regime_label"], "window": meta["window"],
                       "assessment_status": ((regime or {}).get("report") or {}).get("status")},
            "status": r["status"], "variables": r["variables"], "edges": edges,
            "background": {"setpoint_exogeneity_assumed": tiers, "declared": spec["spec"]["background"] if spec else [],
                           "assumptions": r["assumptions"], "limitations": r["limitations"]},
            "sampling": {k: r[k] for k in ("n_rows_input", "n_rows_used", "subsampled", "sampling_strategy",
                                           "effective_sample_size", "min_detectable_effect", "boundary_evidence")},
            "stability": None})  # a resampling diagnostic is slow; absence is recorded, not hidden

    def get_snapshot(self, snapshot_id: str) -> dict[str, Any]:
        """The snapshot plus its latest stability diagnostic, joined on read. The stored snapshot never changes."""
        rec = self.snapshots.get(snapshot_id)
        if rec is None:
            raise self._err(f"Unknown snapshot_id {snapshot_id!r}.", "not_found")
        mine = [r for r in self.stabilities.list() if r["snapshot_id"] == snapshot_id]
        rec["stability"] = mine[0] if mine else None  # list() is newest first
        return rec

    def compute_stability(self, snapshot_id: str, seeds: list[int] | None = None) -> dict[str, Any]:
        """Re-run discovery on the snapshot's data with other subsampling seeds and save how often each edge recurs.

        Slow (one discovery run per seed) and needs the snapshot's dataset loaded in this session. Recurrence under
        row subsampling is a diagnostic, not a causal probability; see engine/discovery/stability.py.
        """
        from dataclasses import replace

        from twinie.engine.discovery.config import DiscoveryConfig
        from twinie.engine.discovery.stability import window_stability

        snap = self.get_snapshot(snapshot_id)
        seeds = tuple(seeds or (100, 101, 102, 103, 104))
        if not 2 <= len(seeds) <= 10 or len(set(seeds)) != len(seeds) or any(isinstance(x, bool) or not isinstance(x, int) or x < 0 for x in seeds):
            raise self._err("seeds must be 2 to 10 distinct non-negative integers.")
        if snap["dataset_id"] not in self.s._datasets:
            raise self._err("The snapshot's dataset is not loaded in this session; reload the same data to compute stability.", "not_found")
        if self.s.get_dataset(snap["dataset_id"])["dataset_fingerprint"] != snap["dataset_fingerprint"]:
            raise self._err("The loaded dataset no longer matches the snapshot's fingerprint.")
        try:
            data = self.s._data(snap["dataset_id"])
            kw = ({"columns": tuple(map(str, data.columns)), "exogenous": tuple(snap.get("exogenous_variables") or ())}
                  if self.s.get_dataset(snap["dataset_id"])["schema_kind"] == "generic" else None)
            result = window_stability(data, DiscoveryConfig(**snap["discovery_config"]), seeds, snap["regime"]["label"], kw)
        except ValueError as exc:
            raise self._err(f"Stability could not be computed: {exc}") from exc
        return self.stabilities.add({"stability_id": f"stab_{uuid.uuid4().hex[:12]}", "created_at": _now(),
                                     "snapshot_id": snapshot_id, "dataset_fingerprint": snap["dataset_fingerprint"], **result})

    def list_snapshots(self, dataset_id: str | None = None) -> list[dict[str, Any]]:
        """Newest first. For a dataset: every snapshot of that data and of its windows."""
        fp = self.fingerprint(dataset_id) if dataset_id else None
        stab = self.stabilities.list()
        return [{"snapshot_id": r["snapshot_id"], "created_at": r["created_at"], "label": r["label"],
                 "report_id": r["report_id"], "investigation_id": r["investigation_id"], "status": r["status"],
                 "has_stability": any(x["snapshot_id"] == r["snapshot_id"] for x in stab),
                 "regime": r["regime"], "edge_count": len(r["edges"]), "spec_version": r["spec_version"],
                 "algorithm": r["algorithm"]["name"], "ci_test": r["algorithm"]["ci_test"]}
                for r in self.snapshots.list() if fp is None or r["lineage_fingerprint"] == fp]

    def compare(self, baseline_id: str, other_id: str) -> dict[str, Any]:
        return compare_snapshots(self.get_snapshot(baseline_id), self.get_snapshot(other_id))

    # ------------------------------------------------------------------ intervention recommendations
    def recommend(self, dataset_id: str, treatment: str, outcome: str, candidates: list[float], goal: dict[str, Any],
                  constraints: dict[str, Any] | None = None, identification_id: str | None = None,
                  baseline_value: float | None = None, single_regime_confirmed: bool = False,
                  temporal_continuity_confirmed: bool = False) -> dict[str, Any]:
        """Screen candidate settings and rank them, by evidence tier. Saves the result; executes nothing."""
        try:
            finite(candidates)
            g, c = Goal.model_validate(goal), Constraints.model_validate(constraints or {})
        except (ValueError, ValidationError) as exc:
            raise self._err(f"Invalid recommendation request: {exc}") from exc
        data = self.s._data(dataset_id)
        if treatment not in data.columns or outcome not in data.columns or treatment == outcome:
            raise self._err("treatment and outcome must be two different columns of the dataset.")
        baseline = float(baseline_value) if baseline_value is not None else float(data[treatment].mean())
        rec = self.get_specification(dataset_id)
        var = next((v for v in (rec["spec"]["variables"] if rec else []) if v["id"] == treatment), None)
        lo, hi = (var["minimum"], var["maximum"]) if var else (None, None)
        reasons: list[str] = []
        tier, rows, ident = "UNSUPPORTED", [], None
        simulated = dataset_id in self.s._simulators
        if identification_id is not None:
            ident = self.s._stored(self.s._identifications, identification_id, "identification_id")
            i = ident["identification"]
            if (ident["dataset_id"], i["treatment"], i["outcome"]) != (dataset_id, treatment, outcome):
                raise self._err("Artifact lineage does not match: that identification is for another dataset or question.")
            if i["status"] != "IDENTIFIED":
                reasons.append(f"the effect of {treatment} on {outcome} is not identified (status {i['status']}); "
                               "Twinie will not recommend a change whose effect it cannot establish.")
            elif not (var and "controllable" in var["roles"]):
                reasons.append(f"{treatment} is not declared controllable (with physical bounds) in the dataset "
                               "specification; roles are never inferred from names.")
            else:
                tier = "IDENTIFIED"
        elif simulated:
            tier = "SIMULATOR_ONLY"
            if outcome not in SIM_METRIC:
                tier = "UNSUPPORTED"
                reasons.append(f"the simulator reports no metric for {outcome!r}.")
        else:
            reasons.append("no identified effect supplied. Pass an identification_id for an IDENTIFIED effect, or use "
                           "a simulator dataset for a simulation experiment. Model-based guesses are not recommended.")
        for x in candidates if tier != "UNSUPPORTED" else []:
            row = {"candidate": float(x), "step": float(x) - baseline, "cost": abs(float(x) - baseline) * c.cost_per_unit,
                   "rejected_because": screen(float(x), baseline, c, lo, hi)}
            if not row["rejected_because"]:
                if tier == "IDENTIFIED":
                    est = self.s.estimate(dataset_id, ident["report_id"], ident["model_id"], identification_id, float(x),
                                          baseline, single_regime_confirmed, temporal_continuity_confirmed)
                    e = est["estimate"]
                    row["evidence"] = {"estimate_id": est["estimate_id"], "status": e["status"], "effect": e["estimated_effect"],
                                       "ci_lower": e["ci_lower"], "ci_upper": e["ci_upper"], "known_caveats": est["known_caveats"],
                                       "evidence_class": e["evidence_class"]}
                    row["meets_goal"] = (meets(g, e["estimated_effect"], e["ci_lower"], e["ci_upper"])
                                         if e["status"] == "ESTIMATED" and e["estimated_effect"] is not None else "not_estimated")
                else:
                    sim = self.s.simulate_intervention(dataset_id, treatment, float(x))
                    delta = sim["metric_deltas"][SIM_METRIC[outcome]]["absolute_change"]
                    row["evidence"] = {"simulation_id": sim["simulation_id"], "outcome_change": delta, "simulation_only": True,
                                       "evidence_class": sim["evidence_class"]}
                    row["meets_goal"] = "simulated" if meets(g, delta, None, None) != "no" else "no"
            rows.append(row)
        if tier == "UNSUPPORTED":
            status, chosen = "NOT_SUPPORTED", None
        else:
            chosen = select(rows, baseline, ("conservative",) if tier == "IDENTIFIED" else ("simulated",))
            status = "NO_FEASIBLE_CANDIDATE" if chosen is None else "RECOMMENDED" if tier == "IDENTIFIED" else "SIMULATION_FINDING"
        if status == "NO_FEASIBLE_CANDIDATE" and any(r.get("meets_goal") == "point_only" for r in rows):
            reasons.append("some candidates meet the goal at the point estimate only; their interval reaches the "
                           "no-change region, so Twinie does not recommend them.")
        record = {
            "recommendation_id": f"rec_{uuid.uuid4().hex[:12]}", "created_at": _now(), "dataset_id": dataset_id,
            "dataset_fingerprint": self.s.get_dataset(dataset_id)["dataset_fingerprint"], "tier": tier, "status": status,
            "treatment": treatment, "outcome": outcome, "baseline_value": baseline, "goal": g.model_dump(),
            "constraints": c.model_dump(), "physical_bounds": [lo, hi], "identification_id": identification_id,
            "candidates": rows, "selected": chosen, "reasons": reasons,
            "evidence_class": chosen["evidence"]["evidence_class"] if chosen else EvidenceClass.UNSUPPORTED_EFFECT,
            "visible_limits": {"reversible_as_stated_by_requester": c.reversible, "cost_is": "relative step size, not money or safety risk",
                               "assumptions": (ident["identification"].get("assumptions", []) if ident else []),
                               "tier_meaning": {"IDENTIFIED": "effect passed the identification gate", "SIMULATOR_ONLY": "synthetic simulator, not a plant",
                                                "UNSUPPORTED": "no supported basis to recommend"}[tier]},
            "approval": {"required": True, "executes_anything": False, "policy": POLICY}}
        return self.recommendations.add(record)

    def get_recommendation(self, recommendation_id: str) -> dict[str, Any]:
        rec = self.recommendations.get(recommendation_id)
        if rec is None:
            raise self._err(f"Unknown recommendation_id {recommendation_id!r}.", "not_found")
        return {**rec, "approvals": [a for a in self.approvals.list() if a["recommendation_id"] == recommendation_id]}

    def decide_recommendation(self, recommendation_id: str, decision: str, decided_by: str, note: str | None = None) -> dict[str, Any]:
        """Record a named person's approval or rejection. It records a decision; it does not act on the plant."""
        rec = self.get_recommendation(recommendation_id)
        if decision not in ("approve", "reject"):
            raise self._err("decision must be 'approve' or 'reject'.")
        if not decided_by or not decided_by.strip() or len(decided_by) > 80:
            raise self._err("decided_by must name the person deciding (1-80 characters).")
        if decision == "approve" and rec["status"] != "RECOMMENDED":
            raise self._err(f"Only an IDENTIFIED recommendation can be approved; this one is {rec['status']}.")
        return self.approvals.add({
            "approval_id": f"apr_{uuid.uuid4().hex[:12]}", "created_at": _now(), "recommendation_id": recommendation_id,
            "decision": decision, "decided_by": decided_by.strip(), "note": note,
            "identity_verified": False, "executed": False})

    # ------------------------------------------------------------------ engineer-declared DAGs & conditional predictions
    def register_engineer_graph(
        self,
        dataset_id: str,
        *,
        version: str,
        variables: list[str],
        edges: list[dict[str, str]],
        author: str,
        source_reference: str,
        assumptions: list[str],
        graph_id: str | None = None,
    ) -> dict[str, Any]:
        """Register and validate an engineer-declared acyclic causal DAG against the dataset and spec."""
        meta = self.s.get_dataset(dataset_id)
        spec_rec = self.get_specification(dataset_id)
        if spec_rec is None:
            raise self._err("Attach a DatasetSpec before registering an engineer-declared DAG.")
        data = self.s._data(dataset_id)
        gid = graph_id or f"eg_{uuid.uuid4().hex[:12]}"
        if self.engineer_graphs.get(gid) is not None:
            raise self._err(f"Engineer graph {gid!r} already exists (declarations are immutable).")
        try:
            dag = EngineerDeclaredDAG(
                graph_id=gid,
                version=version,
                dataset_id=dataset_id,
                variables=tuple(variables),
                edges=tuple(EngineerDeclaredEdge(e["source"], e["target"]) for e in edges),
                dataset_fingerprint=meta["dataset_fingerprint"],
                spec_id=spec_rec["spec_id"],
                spec_version=int(spec_rec["spec_version"]),
                author=author,
                source_reference=source_reference,
                declared_at=datetime.now(timezone.utc),
                assumptions=tuple(assumptions),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise self._err(f"Invalid engineer-declared DAG: {exc}") from exc
        parsed_spec = DatasetSpec.model_validate(spec_rec["spec"])
        compat = validate_engineer_dag_compatibility(
            dag, dataset_id=dataset_id, data=data, spec=parsed_spec,
            spec_id=spec_rec["spec_id"], spec_version=int(spec_rec["spec_version"]),
        )
        if not compat.compatible:
            raise self._err("Engineer-declared DAG is incompatible with dataset/specification: "
                            + "; ".join(f"{i.code}: {i.message}" for i in compat.issues[:5]))
        return self.engineer_graphs.add({
            **dag.to_dict(),
            "created_at": _now(),
            "graph_fingerprint": dag.graph_fingerprint,
            "lineage_fingerprint": self.fingerprint(dataset_id),
            "compatibility": compat.to_dict(),
        })

    def list_engineer_graphs(self, dataset_id: str | None = None) -> list[dict[str, Any]]:
        fp = self.fingerprint(dataset_id) if dataset_id else None
        return [
            r for r in self.engineer_graphs.list()
            if fp is None or r.get("lineage_fingerprint") == fp or r.get("dataset_fingerprint") == fp
        ]

    def get_engineer_graph(self, graph_id: str) -> dict[str, Any]:
        rec = self.engineer_graphs.get(graph_id)
        if rec is None:
            raise self._err(f"Unknown engineer graph_id {graph_id!r}.", "not_found")
        return rec

    def predict_conditional(
        self,
        dataset_id: str,
        graph_id: str,
        *,
        treatment: str,
        outcome: str,
        baseline_value: float,
        target_value: float,
        single_regime_confirmed: bool = False,
        temporal_continuity_confirmed: bool = False,
        seed: int = 42,
    ) -> dict[str, Any]:
        """Compute paired CRN predictions conditional on a registered engineer-declared DAG."""
        meta = self.s.get_dataset(dataset_id)
        graph_rec = self.get_engineer_graph(graph_id)
        if graph_rec["dataset_fingerprint"] != meta["dataset_fingerprint"]:
            raise self._err("Dataset contents do not match the engineer-declared DAG's dataset_fingerprint.")
        spec_rec = self.get_specification(dataset_id)
        if spec_rec is None:
            raise self._err("Dataset has no DatasetSpec; conditional prediction requires an active specification.")
        try:
            dag = EngineerDeclaredDAG.from_dict({**graph_rec, "dataset_id": dataset_id})
        except (KeyError, TypeError, ValueError) as exc:
            raise self._err(f"Corrupt engineer graph declaration: {exc}") from exc
        data = self.s._data(dataset_id)
        parsed_spec = DatasetSpec.model_validate(spec_rec["spec"])
        report = predict_conditional_intervention(
            dag, data, parsed_spec,
            spec_id=spec_rec["spec_id"], spec_version=int(spec_rec["spec_version"]),
            treatment=treatment, outcome=outcome,
            baseline_value=baseline_value, target_value=target_value,
            single_regime_confirmed=single_regime_confirmed,
            temporal_continuity_confirmed=temporal_continuity_confirmed,
            seed=seed,
        )
        return self.conditional_predictions.add({
            "prediction_id": f"cp_{uuid.uuid4().hex[:12]}",
            "created_at": _now(),
            "dataset_id": dataset_id,
            "graph_id": graph_id,
            **report,
        })

    def get_conditional_prediction(self, prediction_id: str) -> dict[str, Any]:
        rec = self.conditional_predictions.get(prediction_id)
        if rec is None:
            raise self._err(f"Unknown prediction_id {prediction_id!r}.", "not_found")
        return rec

    def list_conditional_predictions(self, dataset_id: str | None = None) -> list[dict[str, Any]]:
        fp = self.s.get_dataset(dataset_id)["dataset_fingerprint"] if dataset_id else None
        return [
            r for r in self.conditional_predictions.list()
            if fp is None or r.get("provenance", {}).get("dataset_fingerprint") == fp
        ]
