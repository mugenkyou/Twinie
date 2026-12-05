"""Replay Laboratory.

Three honestly different things:
  exact_replay  reads a saved run back and re-verifies its integrity. Nothing is recomputed.
  reexecute     recomputes the saved question with the saved accepted configuration on the same data
                (fingerprint must match, discovery is forced to recompute) and reports what did and did not reproduce.
  compare_runs  puts two saved runs side by side, lists why they may not be comparable, and scores discovery
                against ground truth only when the data is simulator-generated (the only case where truth exists).
Metrics here are computed from stored records; none are estimated or invented.
"""
from __future__ import annotations

import math
import statistics
from typing import Any

from twinie.application.service import ServiceError, TwinieService

ESTIMATE_TOLERANCE = 1e-9
MIN_SAMPLES_FOR_PERCENTILES = 20  # below this p50/p95 would be dominated by one or two runs, so they are withheld


def _edges(run: dict[str, Any]) -> dict[str, str]:
    d = (run.get("discovery") or {}).get("report") or {}
    return {"|".join(sorted((e["source"], e["target"]))): e["notation"] for e in d.get("edges", [])}


def _effect(run: dict[str, Any]) -> dict[str, Any] | None:
    e = ((run.get("estimate") or {}).get("estimate"))
    return e and {k: e.get(k) for k in ("status", "estimated_effect", "ci_lower", "ci_upper")}


def _fp(run: dict[str, Any], key: str) -> str | None:
    return (run.get("execution") or {}).get(key)


def exact_replay(svc: TwinieService, run_id: str) -> dict[str, Any]:
    run = svc.get_investigation_run(run_id)
    return {"mode": "exact", "recomputed": False, "run_id": run_id, "integrity": run.get("integrity"),
            "execution": run.get("execution"), "headline": run.get("headline"), "status": run.get("status"),
            "note": "Read back from the saved record; nothing was recomputed."
                    + ("" if run.get("execution") else " This run predates execution records, so there is no stage timeline.")}


def reexecute(svc: TwinieService, run_id: str) -> dict[str, Any]:
    from twinie.application.workflow import run_investigation

    stored = svc.get_investigation_run(run_id)
    ex = stored.get("execution")
    if not ex or not ex.get("canonical_configuration"):
        raise ServiceError("This run has no saved configuration fingerprint, so it cannot be re-executed.")
    cfg = ex["canonical_configuration"]
    ds = stored["dataset_id"]
    try:
        meta = svc.get_dataset(ds)
    except ServiceError as exc:
        raise ServiceError(f"Dataset {ds} is not loaded in this session (sessions are in memory); load the same data "
                           f"and re-run, or use exact replay. ({exc})", "not_found") from exc
    if meta["dataset_fingerprint"] != ex["dataset_fingerprint"]:
        raise ServiceError("The loaded dataset's fingerprint differs from the one this run used; re-execution would not be a replay.")
    opts = cfg.get("options") or {}
    with svc.fresh_discovery():
        new = run_investigation(svc, ds, stored["treatment"], stored["outcome"], routing_decision_id=cfg.get("routing_decision_id"),
                                title=None, **opts)
    old_e, new_e = _edges(stored), _edges(new)
    eo, en = _effect(stored), _effect(new)
    same_effect = (eo is None and en is None) or (eo and en and eo["status"] == en["status"] and all(
        (eo[k] is None and en[k] is None) or (eo[k] is not None and en[k] is not None and abs(eo[k] - en[k]) <= ESTIMATE_TOLERANCE)
        for k in ("estimated_effect", "ci_lower", "ci_upper")))
    checks = {"dataset_fingerprint_matches": True,
              "configuration_fingerprint_matches": _fp(new, "configuration_fingerprint") == ex["configuration_fingerprint"],
              "status_matches": new["status"] == stored["status"], "discovery_edges_match": old_e == new_e,
              "estimate_matches": bool(same_effect)}
    disc_stage = next((s for s in new["execution"]["stages"] if s["stage_name"] == "discovery"), {})
    return {"mode": "reexecute", "recomputed": True, "original_run_id": run_id, "new_run_id": new["run_id"],
            "checks": checks, "reproduced": all(checks.values()),
            "edge_differences": {"only_original": sorted(set(old_e) - set(new_e)), "only_new": sorted(set(new_e) - set(old_e)),
                                 "changed": sorted(k for k in set(old_e) & set(new_e) if old_e[k] != new_e[k])},
            "original_estimate": eo, "new_estimate": en,
            "durations_ms": {"original": ex.get("duration_ms"), "new": new["execution"]["duration_ms"]},
            "discovery_recomputed": disc_stage.get("status") not in ("SKIPPED", "PENDING") and not (disc_stage.get("output_reference") or {}).get("served_from_cache", False),
            "note": "Discovery is seeded, so an identical configuration on identical data is expected to reproduce; "
                    "any difference listed above is a real difference, not noise added by the lab."}


def _ground_truth(svc: TwinieService, run: dict[str, Any]) -> dict[str, Any] | None:
    """Skeleton and orientation scores against the simulator's known graph. Only for simulator-generated data."""
    meta = svc._datasets.get(run["dataset_id"]) or run.get("dataset") or {}
    if not meta.get("synthetic") or not (run.get("discovery") or {}).get("report_id"):
        return None
    from twinie.evaluation.discovery.benchmark import derive_latent_projected_edges, score_discovery_report
    from twinie.engine.discovery import DiscoveredEdge, DiscoveryReport
    from twinie.engine.simulator import GroundTruthSpec, load_simulator_config
    from importlib import resources

    with resources.as_file(resources.files("twinie").joinpath("configs", "simulator.yaml")) as p:
        spec = GroundTruthSpec.from_config(load_simulator_config(p))
    try:
        report = svc.registry.get_report(run["discovery"]["report_id"])
    except (KeyError, LookupError):
        rep_dict = (run.get("discovery") or {}).get("report")
        if not isinstance(rep_dict, dict):
            return None
        edges = tuple(
            DiscoveredEdge(
                source=e["source"], target=e["target"],
                source_endpoint=e["source_endpoint"], target_endpoint=e["target_endpoint"],
                notation=e["notation"],
            )
            for e in (rep_dict.get("edges") or [])
        )
        report = DiscoveryReport(
            status=rep_dict.get("status", "UNKNOWN"),
            algorithm=rep_dict.get("algorithm", ""),
            ci_test=rep_dict.get("ci_test", ""),
            alpha=float(rep_dict.get("alpha", 0.05)),
            n_rows_input=int(rep_dict.get("n_rows_input", 0)),
            n_rows_used=int(rep_dict.get("n_rows_used", 0)),
            variables=tuple(rep_dict.get("variables") or ()),
            edges=edges,
            sampling_strategy=rep_dict.get("sampling_strategy", "uniform"),
            subsampled=bool(rep_dict.get("subsampled", False)),
            regime_label=rep_dict.get("regime_label"),
            enforce_setpoint_tiers=bool(rep_dict.get("enforce_setpoint_tiers", False)),
            assumptions=tuple(rep_dict.get("assumptions") or ()),
            limitations=tuple(rep_dict.get("limitations") or ()),
            reason=rep_dict.get("reason"),
            min_detectable_effect=rep_dict.get("min_detectable_effect"),
            effective_sample_size=bool(rep_dict.get("effective_sample_size", False)),
            boundary_evidence=rep_dict.get("boundary_evidence"),
            exogenous_variables=tuple(rep_dict.get("exogenous_variables") or ()),
        )
    sc = score_discovery_report(report, derive_latent_projected_edges(spec, variables=tuple(report.variables)))
    keys = ("skeleton_precision", "skeleton_recall", "skeleton_f1", "fully_oriented_rate", "ambiguity_rate",
            "incompatible_rate", "definite_ancestral_claims", "false_definite_ancestral_claims", "false_definite_claim_edges")
    return {k: sc[k] for k in keys}


def _comparability(a: dict[str, Any], b: dict[str, Any]) -> list[str]:
    ea, eb = a.get("execution") or {}, b.get("execution") or {}
    w = []
    if not ea or not eb:
        w.append("One of these runs has no execution record (saved before execution records existed); fingerprints cannot be compared.")
    if ea.get("dataset_fingerprint") != eb.get("dataset_fingerprint"):
        w.append("The runs used different data (dataset fingerprints differ): differences may come from the data, not the configuration.")
    if (a["treatment"], a["outcome"]) != (b["treatment"], b["outcome"]):
        w.append("The runs ask different questions (treatment/outcome differ): effect estimates are not comparable.")
    if a.get("workflow") != b.get("workflow"):
        w.append("The runs used different workflow versions.")
    if (a.get("routing") or {}).get("router") != (b.get("routing") or {}).get("router"):
        w.append("The runs used different routers.")
    if a["status"] != "completed" or b["status"] != "completed":
        w.append("At least one run did not complete; its missing results are not zeros.")
    if ea and eb and ea.get("configuration_fingerprint") == eb.get("configuration_fingerprint"):
        w.append("The two runs have the same configuration fingerprint: any difference is due to the run, not the configuration.")
    return w


def compare_runs(svc: TwinieService, run_a: str, run_b: str) -> dict[str, Any]:
    a, b = svc.get_investigation_run(run_a), svc.get_investigation_run(run_b)
    ea, eb = _edges(a), _edges(b)
    side = lambda r: {"run_id": r["run_id"], "status": r["status"], "headline": r["headline"],  # noqa: E731
                      "configuration_fingerprint": _fp(r, "configuration_fingerprint"),
                      "dataset_fingerprint": _fp(r, "dataset_fingerprint"),
                      "selected_configuration": (r.get("routing") or {}).get("selected"),
                      "estimate": _effect(r), "edge_count": len(_edges(r)), "duration_ms": _fp(r, "duration_ms"),
                      "ground_truth": _ground_truth(svc, r)}
    sa, sb = side(a), side(b)
    ca, cb = sa["selected_configuration"] or {}, sb["selected_configuration"] or {}
    return {"mode": "compare", "a": sa, "b": sb, "warnings": _comparability(a, b),
            "configuration_differences": {k: [ca.get(k), cb.get(k)] for k in sorted(set(ca) | set(cb)) if ca.get(k) != cb.get(k)},
            "edge_differences": {"only_a": sorted(set(ea) - set(eb)), "only_b": sorted(set(eb) - set(ea)),
                                 "changed": {k: [ea[k], eb[k]] for k in sorted(set(ea) & set(eb)) if ea[k] != eb[k]}},
            "ground_truth_note": ("Ground-truth metrics are shown only for simulator-generated data, where the true graph is known. "
                                  "For uploaded data there is no ground truth and none is implied.")}


def _stats(xs: list[float]) -> dict[str, Any]:
    out: dict[str, Any] = {"n": len(xs)}
    if not xs:
        return out
    out.update(min=min(xs), max=max(xs), mean=round(statistics.fmean(xs), 3))
    if len(xs) >= MIN_SAMPLES_FOR_PERCENTILES:
        q = statistics.quantiles(xs, n=100, method="inclusive")
        out.update(p50=round(q[49], 3), p95=round(q[94], 3))
    else:
        out["percentiles_withheld"] = f"needs at least {MIN_SAMPLES_FOR_PERCENTILES} runs (have {len(xs)})"
    return out


def operational_metrics(svc: TwinieService) -> dict[str, Any]:
    """Measured from recorded executions only. Unfinished runs count towards status totals but not durations."""
    runs = svc.executions.list()
    by_status: dict[str, int] = {}
    stage_d: dict[str, list[float]] = {}
    stage_status: dict[str, dict[str, int]] = {}
    cache_hits = 0
    for r in runs:
        by_status[r["overall_status"]] = by_status.get(r["overall_status"], 0) + 1
        for s in r["stages"]:
            stage_status.setdefault(s["stage_name"], {})[s["status"]] = stage_status.get(s["stage_name"], {}).get(s["status"], 0) + 1
            if s["duration_ms"] is not None and math.isfinite(s["duration_ms"]):
                stage_d.setdefault(s["stage_name"], []).append(s["duration_ms"])
            if s["stage_name"] == "discovery" and (s.get("output_reference") or {}).get("served_from_cache"):
                cache_hits += 1
    done = [r["duration_ms"] for r in runs if r.get("duration_ms") is not None]
    return {"runs": len(runs), "by_status": by_status, "run_duration_ms": _stats(done),
            "stage_duration_ms": {k: _stats(v) for k, v in stage_d.items()}, "stage_status": stage_status,
            "discovery_cache_hits": cache_hits, "min_samples_for_percentiles": MIN_SAMPLES_FOR_PERCENTILES,
            "note": "Computed from recorded executions in this data directory. Durations include only stages that ran."}


def run_experiment(svc: TwinieService, mode: str, run_id: str, other_run_id: str | None = None) -> dict[str, Any]:
    """Run a replay-lab experiment and save the result (write-once). Lives here, not in the service: the service
    must never import the evaluation package (see tests/test_mcp_server.py)."""
    import uuid
    from datetime import datetime, timezone

    if mode == "exact":
        result = exact_replay(svc, run_id)
    elif mode == "reexecute":
        result = reexecute(svc, run_id)
    elif mode == "compare":
        if not other_run_id:
            raise ServiceError("compare needs other_run_id.")
        result = compare_runs(svc, run_id, other_run_id)
    else:
        raise ServiceError("mode must be exact, reexecute or compare.")
    eid = f"exp_{uuid.uuid4().hex[:12]}"
    svc.experiments.add({"experiment_id": eid, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                         "mode": mode, "run_id": run_id, "other_run_id": other_run_id, "result": result})
    return {"experiment_id": eid, **result, "mode": mode}
