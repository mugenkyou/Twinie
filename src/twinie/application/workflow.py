"""Unified investigation: one call that runs the existing pipeline stages in order and returns one result.

    quality -> regime -> routing (explicit acceptance) -> discovery -> PAG/partial SCM -> identification
    -> estimation (only when identified) -> conditional-slope diagnostic -> memory context -> persistence

Every stage calls the existing TwinieService method, so REST and MCP get identical behaviour. A stage that
abstains or fails stops the stages that depend on it, and the overall status says why. Nothing here enables an
assumption: setpoint exogeneity comes only from the person's acceptance of a routing decision, and the estimator's
single-regime and temporal-continuity confirmations only from the caller. Memory is read after the analysis and
never feeds back into it.
"""
from __future__ import annotations

from collections import Counter
import logging
from typing import TYPE_CHECKING, Any
import uuid

from twinie.application.execution import ExecutionRecorder, configuration_fingerprint
from twinie.engine.diagnostics.conditional_slope import ConditionalSlopeConfig, conditional_slope

if TYPE_CHECKING:
    from twinie.application.service import TwinieService

log = logging.getLogger("twinie.workflow")
WORKFLOW = "unified_investigation_v1"
from twinie.application.execution.model import STAGE_ORDER as STAGES


_MARKS = {("TAIL", "ARROW"): "-->", ("ARROW", "TAIL"): "-->", ("CIRCLE", "ARROW"): "o->", ("ARROW", "CIRCLE"): "o->",
          ("CIRCLE", "CIRCLE"): "o-o", ("ARROW", "ARROW"): "<->", ("TAIL", "CIRCLE"): "--o", ("CIRCLE", "TAIL"): "--o",
          ("TAIL", "TAIL"): "---"}


def graph_uncertainty(report: dict[str, Any]) -> dict[str, Any]:
    """How much of the PAG is settled. Circle marks are unresolved orientations, not mechanisms."""
    edges = report.get("edges") or []
    marks = Counter(_MARKS.get((e["source_endpoint"], e["target_endpoint"]), "other") for e in edges)
    uncertain = sum(1 for e in edges if "CIRCLE" in (e["source_endpoint"], e["target_endpoint"]))
    return {"edges": len(edges), "by_notation": dict(sorted(marks.items())),
            "definite_directed": marks.get("-->", 0), "bidirected": marks.get("<->", 0),
            "with_unresolved_endpoints": uncertain,
            "note": "Edges with a circle endpoint (o->, o-o, --o) have an unresolved orientation; they are not "
                    "established causal mechanisms. <-> means a latent common cause is possible."}


class _Run:
    def __init__(self, recorder: ExecutionRecorder) -> None:
        self.stages: list[dict[str, Any]] = []
        self.abstentions: list[dict[str, str]] = []
        self.failures: list[dict[str, str]] = []
        self.recorder = recorder

    def begin(self, name: str, **kw: Any) -> None:
        self.recorder.begin(name, **kw)

    def stage(self, name: str, status: str, summary: str, evidence: list | None = None,
              assumptions: list | None = None, **detail: Any) -> None:
        self.stages.append({"stage": name, "status": status, "summary": summary, **detail})
        self.recorder.end(name, status, summary, output_reference=detail or None, evidence=evidence,
                          assumptions=assumptions)
        if status == "abstained":
            self.abstentions.append({"stage": name, "reason": summary})
        if status == "failed":
            self.failures.append({"stage": name, "reason": summary})

    def skip_rest(self, after: str, reason: str) -> None:
        done = {s["stage"] for s in self.stages}
        for name in STAGES[STAGES.index(after) + 1:]:
            if name not in done and name != "persistence":
                self.stages.append({"stage": name, "status": "skipped", "summary": reason})
                self.recorder.end(name, "skipped", reason)


def _diagnostic_windows(svc: TwinieService, dataset_id: str, windows: list[dict[str, Any]] | None):
    """Explicit windows over this dataset, else the reference/current windows of the latest regime check."""
    if windows:
        data = svc._data(dataset_id)
        out = []
        for w in windows:
            start, end = w["start"], w["end"]  # validated by run_investigation
            out.append((str(w.get("label") or f"rows {start}-{end}"), data.iloc[start:end]))
        return dataset_id, "caller", out
    meta = svc.get_dataset(dataset_id)
    for source in (dataset_id, meta["parent_dataset_id"]):
        reg = svc._regime.get(source) if source else None
        if reg:
            data = svc._data(source)
            r, c = reg["reference_window"], reg["current_window"]
            return source, "regime_check", [(f"reference rows {r['start']}-{r['end']}", data.iloc[r["start"]:r["end"]]),
                                            (f"current rows {c['start']}-{c['end']}", data.iloc[c["start"]:c["end"]])]
    return None, None, []


def _routing_summary(decision: dict[str, Any]) -> dict[str, Any]:
    """Structured NeuroRoute metadata recorded on the execution stage without altering router output."""
    candidates = decision.get("candidates") or []
    return {
        "decision_id": decision.get("decision_id"),
        "router": decision.get("router"),
        "decision_status": decision.get("status"),
        "selected_candidate": decision.get("selected_candidate"),
        "sufficiently_supported": decision.get("sufficiently_supported"),
        "support_reasons": list(decision.get("support_reasons") or []),
        "candidates_evaluated": len(candidates),
        "eligible_count": sum(1 for c in candidates if c.get("eligible")),
        "rejected_count": len(decision.get("rejected") or []),
        "score_note": decision.get("score_note"),
        "candidates": [
            {
                "key": c.get("key"),
                "label": c.get("label"),
                "eligible": c.get("eligible"),
                "rank": c.get("rank"),
                "rank_key": c.get("rank_key"),
                "evidence_applies": c.get("evidence_applies"),
                "reasons": list(c.get("reasons") or []),
                "assumptions": list(c.get("assumptions") or []),
            }
            for c in candidates
        ],
    }


def validate_request(svc: TwinieService, dataset_id: str, treatment: str, outcome: str, *, routing_decision_id=None,
                     diagnostic_controls=None, diagnostic_windows=None, title=None, engineer_graph_id=None):
    """A bad request is an error, not an abstention. Returns the dataset summary and the routing decision (or None)."""
    from twinie.application.service import ServiceError

    meta = svc.get_dataset(dataset_id)
    if treatment == outcome:
        raise ServiceError("treatment and outcome must be distinct variables.")
    for v in (treatment, outcome, *(diagnostic_controls or [])):
        if v not in meta["columns"]:
            raise ServiceError(f"Variable {v!r} is not a column of dataset {dataset_id!r}.")
    if title is not None and not 0 < len(title) <= 120:
        raise ServiceError("title must be 1-120 characters.")
    if diagnostic_windows is not None:
        if not 2 <= len(diagnostic_windows) <= 6:
            raise ServiceError("diagnostic_windows needs 2 to 6 windows.")
        for w in diagnostic_windows:
            start, end, label = (w.get("start"), w.get("end"), w.get("label")) if isinstance(w, dict) else (None,) * 3
            if not (isinstance(start, int) and isinstance(end, int) and 0 <= start < end <= meta["row_count"]):
                raise ServiceError(f"Each diagnostic window needs integer start < end within [0, {meta['row_count']}].")
            if label is not None and not (isinstance(label, str) and 0 < len(label) <= 64):
                raise ServiceError("A diagnostic window label must be 1-64 characters.")
    decision = None
    if routing_decision_id is not None:
        decision = svc.get_routing_decision(routing_decision_id)
        if decision["dataset_id"] != dataset_id:
            raise ServiceError(f"Routing decision {routing_decision_id} was made for another dataset.")
    if engineer_graph_id is not None:
        svc.context.get_engineer_graph(engineer_graph_id)
    return meta, decision


def run_investigation(svc: TwinieService, dataset_id: str, treatment: str, outcome: str, *,
                      routing_decision_id: str | None = None, setpoints_exogenous_confirmed: bool = False,
                      target_value: float | None = None,
                      baseline_value: float | None = None, single_regime_confirmed: bool = False,
                      temporal_continuity_confirmed: bool = False, diagnostic_controls: list[str] | None = None,
                      diagnostic_windows: list[dict[str, Any]] | None = None, title: str | None = None,
                      engineer_graph_id: str | None = None,
                      run_id: str | None = None, recorder: ExecutionRecorder | None = None) -> dict[str, Any]:
    from twinie.application.service import ServiceError, _now_us

    meta, decision = validate_request(svc, dataset_id, treatment, outcome, routing_decision_id=routing_decision_id,
                                      diagnostic_controls=diagnostic_controls, diagnostic_windows=diagnostic_windows,
                                      title=title, engineer_graph_id=engineer_graph_id)

    recorder = recorder or ExecutionRecorder(run_id, dataset_id, treatment, outcome, meta.get("dataset_fingerprint"),
                                             workflow_version=WORKFLOW, registry=svc.executions)
    run = _Run(recorder)
    options = {"target_value": target_value, "baseline_value": baseline_value,
               "single_regime_confirmed": single_regime_confirmed,
               "temporal_continuity_confirmed": temporal_continuity_confirmed,
               "setpoints_exogenous_confirmed": setpoints_exogenous_confirmed,
               "diagnostic_controls": diagnostic_controls, "diagnostic_windows": diagnostic_windows,
               "engineer_graph_id": engineer_graph_id}

    def set_fingerprint() -> None:
        """Everything that determines the analysis: question, accepted routing configuration, confirmations, options."""
        d = decision
        cfg = {"workflow": WORKFLOW, "dataset_fingerprint": meta.get("dataset_fingerprint"), "treatment": treatment,
               "outcome": outcome, "router": d and d["router"], "routing_decision_id": d and d["decision_id"],
               "selected_configuration": d and d["selected"], "routing_accepted": bool(d and d["accepted"]),
               "acknowledged_setpoint_exogeneity": bool(d and d["accepted"] and d["acceptances"]
                                                        and d["acceptances"][-1].get("acknowledged_setpoint_exogeneity")),
               "options": options}
        fp, text = configuration_fingerprint(cfg)
        recorder.set_configuration(cfg, fp, text)

    res: dict[str, Any] = {"workflow": WORKFLOW, "dataset_id": dataset_id, "treatment": treatment, "outcome": outcome,
                           "dataset": meta, "quality": None, "regime": None, "routing": None, "discovery": None,
                           "graph_uncertainty": None, "model_id": None, "identification": None, "estimate": None,
                           "diagnostics": None, "simulation": None, "memory_context": None, "investigation_id": None}
    run.begin("dataset", configuration={"dataset_id": dataset_id})
    run.stage("dataset", "ok", f"{meta['row_count']} rows, {len(meta['columns'])} columns"
              + (" (synthetic)" if meta["synthetic"] else ""))

    def finish(status: str, headline: str) -> dict[str, Any]:
        set_fingerprint()
        return _finish(svc, run, res, status, headline, decision, title, _now_us)

    # ---- quality: an observation, so it is run when missing
    run.begin("quality", input_reference={"dataset_id": dataset_id})
    quality = svc._quality.get(dataset_id) or svc.assess_quality(dataset_id)
    res["quality"] = quality
    if quality["status"] == "FAIL":
        run.stage("quality", "abstained", "Data quality FAILED; no causal analysis is run on this data.",
                  issues=[i.get("message") for i in quality.get("issues", [])][:5])
        run.skip_rest("quality", "Stopped: data quality failed.")
        return finish("abstained", "Data quality failed, so no causal conclusion is drawn.")
    run.stage("quality", "warning" if quality["status"] == "WARNING" else "ok", f"Data quality {quality['status']}.")

    # ---- regime: from the person's regime checks; Twinie does not find boundaries itself
    from twinie.intelligence.adaptive import regime_fit
    run.begin("regime")
    parent = meta["parent_dataset_id"]
    fit = regime_fit(meta, svc._regime.get(dataset_id), svc._regime.get(parent) if parent else None)
    res["regime"] = {"fit": fit, "check": svc._regime.get(dataset_id) or (svc._regime.get(parent) if parent else None)}
    run.stage("regime", {"single_regime": "ok", "straddles_change": "abstained"}.get(fit["verdict"], "warning"),
              fit["reason"])
    if fit["verdict"] == "straddles_change":
        run.skip_rest("regime", "Stopped: the data spans a detected regime change.")
        return finish("abstained", "The data spans a detected regime change; analyse each regime separately.")

    # ---- routing: recommend, then wait for a person to accept
    run.begin("routing", configuration={"setpoints_exogenous_confirmed": setpoints_exogenous_confirmed,
                                        "routing_decision_id": routing_decision_id})
    if decision is None:
        decision = svc.route(dataset_id, setpoints_exogenous_confirmed=setpoints_exogenous_confirmed,
                             treatment=treatment, outcome=outcome)
        recorder.event("ROUTING_DECISION_CREATED", "routing", {"decision_id": decision["decision_id"],
                                                               "status": decision["status"]})
    res["routing"] = decision
    route_meta = _routing_summary(decision)
    if decision["status"] != "recommended":
        why = " ".join(decision["rationale"]) or decision["status"]
        run.stage("routing", "abstained" if decision["status"] == "abstained" else "needs_input", why,
                  missing_inputs=decision["missing_inputs"], **route_meta)
        run.skip_rest("routing", "Stopped: no configuration can be recommended.")
        return finish("abstained", "No supported discovery configuration fits this data: " + why)
    if not decision["accepted"]:
        run.stage("routing", "needs_input", "Recommendation ready; it must be accepted before discovery runs.",
                  **route_meta)
        run.skip_rest("routing", "Waiting for the routing decision to be accepted.")
        return finish("needs_acceptance", f"Review and accept routing decision {decision['decision_id']}, then "
                                          "run the investigation again with it.")
    acceptance = decision["acceptances"][-1]
    recorder.event("ROUTING_DECISION_ACCEPTED", "routing", {"decision_id": decision["decision_id"],
                                                            "accepted_at": acceptance.get("created_at"),
                                                            "configuration": acceptance.get("config")})
    if acceptance.get("acknowledged_setpoint_exogeneity"):
        recorder.event("ASSUMPTION_ACKNOWLEDGED", "routing", {
            "assumption": "setpoint exogeneity", "decision_id": decision["decision_id"], "accepted_at": acceptance.get("created_at"),
            "applies_to": acceptance.get("config"), "texts": decision.get("assumptions_to_confirm", []),
            "identity": "not available (single-user prototype; no authentication)"})
    set_fingerprint()
    label = next((c["label"] for c in decision["candidates"] if c["key"] == decision["selected_candidate"]),
                 decision["selected_candidate"])
    run.stage("routing", "ok" if decision["sufficiently_supported"] else "warning",
              label + (" (sufficiently supported)" if decision["sufficiently_supported"]
                                                         else " (NOT sufficiently supported by evaluation evidence)"),
              evidence=[decision.get("evidence")] if decision.get("evidence") else [],
              assumptions=decision.get("assumptions", []), **route_meta)

    # ---- discovery
    run.begin("discovery", configuration=decision["selected"])
    try:
        disc = svc.discover(dataset_id, config=decision["selected"], routing_decision_id=decision["decision_id"],
                            acknowledge_setpoint_exogeneity=bool(acceptance.get("acknowledged_setpoint_exogeneity")))
    except ServiceError as exc:
        run.stage("discovery", "failed", str(exc))
        run.skip_rest("discovery", "Stopped: discovery failed.")
        return finish("failed", f"Discovery failed: {exc}")
    res["discovery"] = disc
    res["graph_uncertainty"] = graph_uncertainty(disc["report"])
    if disc["setpoint_exogeneity_assumed"]:
        res["graph_uncertainty"]["note"] += (" Edges out of the setpoints are oriented by the accepted setpoint-"
                                             "exogeneity assumption, not by the data alone.")
    if disc["report"]["status"] != "SUCCESS":
        run.stage("discovery", "abstained", disc["report"].get("reason") or disc["report"]["status"])
        run.skip_rest("discovery", "Stopped: discovery returned no usable graph.")
        return finish("abstained", "Discovery could not produce a graph from this data.")
    g = res["graph_uncertainty"]
    run.stage("discovery", "ok", f"{g['edges']} edges: {g['definite_directed']} definite -->, "
                                 f"{g['with_unresolved_endpoints']} with unresolved endpoints."
              + (" (served from the seeded discovery cache: duration is a cache hit, not a computation)"
                 if getattr(svc._tls, "cache_hit", False) else ""),
              report_id=disc["report_id"], served_from_cache=bool(getattr(svc._tls, "cache_hit", False)))

    # ---- PAG -> partial SCM
    run.begin("model", input_reference={"report_id": disc["report_id"]})
    try:
        model = svc.build_model(dataset_id, disc["report_id"])
    except ServiceError as exc:
        run.stage("model", "failed", str(exc))
        run.skip_rest("model", "Stopped: the partial SCM could not be built.")
        return finish("failed", f"Model building failed: {exc}")
    res["model_id"] = model["model_id"]
    run.stage("model", "ok", f"Partial SCM {model['model_id']} built from the PAG.")

    # ---- identification
    run.begin("identification", input_reference={"model_id": model["model_id"]},
              configuration={"treatment": treatment, "outcome": outcome})
    try:
        ident = svc.identify(dataset_id, disc["report_id"], model["model_id"], treatment, outcome)
    except ServiceError as exc:
        run.stage("identification", "failed", str(exc))
        run.skip_rest("identification", "Stopped: identification failed.")
        return finish("failed", f"Identification failed: {exc}")
    i = ident["identification"]
    res["identification"] = {k: v for k, v in ident.items() if k != "memory_context"}
    res["memory_context"] = ident["memory_context"]
    identified = i["status"] == "IDENTIFIED"
    run.stage("identification", "ok" if identified else "abstained",
              (f"Identified with adjustment set {i['adjustment_set']}"
               + (" (the graph implies NO effect; the estimator tests that claim)" if i["implied_null_effect"] else ""))
              if identified else f"{i['status']}: " + (i["reasoning"][-1] if i["reasoning"] else "not identifiable."),
              identification_id=ident["identification_id"], assumptions=list(i.get("assumptions", [])))

    # ---- estimation: only when identification permits
    est = None
    if identified:
        run.begin("estimation", input_reference={"identification_id": ident["identification_id"]})
    if not identified:
        run.stage("estimation", "skipped", "Not estimated: the effect is not identifiable from this graph.")
    else:
        data = svc._data(dataset_id)[treatment].dropna()
        contrast = "caller"
        if target_value is None:
            target_value, baseline_value, contrast = (float(data.mean() + 0.5 * data.std()), float(data.mean()),
                                                      "default: treatment mean + 0.5 SD versus its mean")
        try:
            est = svc.estimate(dataset_id, disc["report_id"], model["model_id"], ident["identification_id"],
                               target_value, baseline_value, single_regime_confirmed, temporal_continuity_confirmed)
        except ServiceError as exc:
            run.stage("estimation", "failed", str(exc))
        if est is not None:
            e = est["estimate"]
            res["estimate"] = {**{k: v for k, v in est.items() if k != "memory_context"}, "contrast": contrast}
            res["memory_context"] = est["memory_context"]
            if e["status"] == "ESTIMATED":
                run.stage("estimation", "warning" if est["known_caveats"] else "ok",
                          f"Effect {e['estimated_effect']:.4g} (95% CI {e['ci_lower']:.4g} to {e['ci_upper']:.4g})."
                          + (" The graph implies no effect and the data did not contradict that."
                             if i["implied_null_effect"] else ""),
                          estimate_id=est["estimate_id"])
            else:
                run.stage("estimation", "abstained", f"{e['status']}: " + (e["reasoning"][-1] if e["reasoning"]
                                                                            else "the estimator abstained."),
                          estimate_id=est["estimate_id"])

    # ---- conditional-slope diagnostic: advisory, never changes the result above
    run.begin("diagnostics")
    try:
        source, origin, windows = _diagnostic_windows(svc, dataset_id, diagnostic_windows)
        controls = (diagnostic_controls if diagnostic_controls is not None
                    else [c for c in i["adjustment_set"] or [] if c not in (treatment, outcome)] if identified else None)
        if len(windows) < 2:
            run.stage("diagnostics", "skipped", "No operating windows to compare: run a regime check or pass "
                                                "diagnostic_windows.")
        elif controls is None:
            run.stage("diagnostics", "skipped", "No valid adjustment set to hold fixed, because the effect is not "
                                                "identified; pass diagnostic_controls to run the slope comparison.")
        else:
            diag = conditional_slope(windows, ConditionalSlopeConfig(treatment, outcome, tuple(controls)))
            diag.update({"source_dataset_id": source, "windows_from": origin,
                         "controls_from": "caller" if diagnostic_controls is not None else "identification adjustment set"})
            res["diagnostics"] = {"conditional_slope": diag}
            c = diag["comparisons"][0] if diag["comparisons"] else None
            status = ("warning" if diag["status"] != "OK" or (c and (c["verdict"] == "slope_differs" or c["warnings"]))
                      else "ok")
            run.stage("diagnostics", status,
                      f"Conditional slope of {outcome} on {treatment} given {controls or 'nothing'}: "
                      + (c["verdict"].replace("_", " ") if c else diag["status"]) + ".")
    except (ValueError, ServiceError) as exc:
        run.stage("diagnostics", "failed", f"Diagnostic could not run: {exc}")

    # ---- simulation branch (parallel to diagnostics & memory: only runs when a real simulation model applies)
    run.begin("simulation")
    if not identified or est is None or est["estimate"]["status"] != "ESTIMATED":
        run.stage("simulation", "skipped", "Not simulated: no estimated causal contrast to propagate.")
    elif engineer_graph_id is not None:
        try:
            inferred_baseline = est["estimate"].get("baseline_value")
            if inferred_baseline is None:
                inferred_baseline = float(svc._data(dataset_id)[treatment].dropna().mean())
            target_val = float(target_value if target_value is not None else est["estimate"].get("target_value") or (svc._data(dataset_id)[treatment].dropna().mean() + 0.5 * svc._data(dataset_id)[treatment].dropna().std()))
            pred = svc.context.predict_conditional(
                dataset_id, engineer_graph_id,
                treatment=treatment, outcome=outcome,
                baseline_value=float(baseline_value if baseline_value is not None else inferred_baseline),
                target_value=target_val,
                single_regime_confirmed=single_regime_confirmed,
                temporal_continuity_confirmed=temporal_continuity_confirmed,
            )
            res["simulation"] = pred
            if pred["status"] == "CONDITIONALLY_PREDICTED":
                run.stage(
                    "simulation", "ok",
                    f"Conditional prediction under engineer DAG {engineer_graph_id}: delta={pred['paired_difference']:+.4g}.",
                    prediction_id=pred["prediction_id"], graph_origin=pred["provenance"]["graph_origin"],
                    evidence_classification=pred["evidence_classification"], paired_difference=pred["paired_difference"],
                )
            else:
                reason_text = "; ".join(r.get("message", "") for r in pred.get("reasons", [])) or pred["status"]
                run.stage("simulation", "abstained", reason_text, prediction_id=pred["prediction_id"])
        except ServiceError as exc:
            run.stage("simulation", "failed", f"Conditional prediction failed: {exc}")
    else:
        parent_id = meta.get("parent_dataset_id")
        sim_id = (dataset_id if dataset_id in svc._simulators
                  else parent_id if parent_id and parent_id in svc._simulators else None)
        if sim_id is not None and treatment in ("coolant_setpoint", "machine_load_setpoint"):
            # Pass a valid numeric setpoint matching target contrast for paired simulator verification.
            sim_target = float(svc._data(dataset_id)[treatment].mean() + 0.5 * svc._data(dataset_id)[treatment].std()) if target_value is None else float(target_value)
            try:
                sim_res = svc.simulate_intervention(sim_id, treatment, sim_target)
                res["simulation"] = sim_res
                deltas = sim_res.get("metric_deltas") or {}
                delta_str = ", ".join(f"{k}: {v.get('absolute_change'):+.4g}" for k, v in deltas.items() if isinstance(v, dict))
                run.stage(
                    "simulation", "ok",
                    f"Simulator paired intervention ({treatment}={sim_target:.4g}, SIMULATOR_ONLY): {delta_str or 'completed'}.",
                    simulation_id=sim_res.get("simulation_id"), evidence_class=sim_res.get("evidence_class"),
                    metric_deltas=deltas,
                )
            except ServiceError as exc:
                run.stage("simulation", "failed", f"Intervention simulation failed: {exc}")
        else:
            run.stage("simulation", "skipped", "Not simulated: dataset has no simulator scenario or engineer-declared DAG for this treatment.")

    # ---- memory (already attached by identify/estimate, read-only)
    run.begin("memory")
    mc = res["memory_context"] or {}
    if mc.get("error"):
        run.stage("memory", "failed", mc["error"] + " The causal result above is unaffected.")
    else:
        n_contra = len(mc.get("contradictions_with_current") or [])
        run.stage("memory", "warning" if n_contra else "ok",
                  f"{len(mc.get('claims') or [])} related historical claim(s), {n_contra} contradicting this result.")

    estimated = est is not None and est["estimate"]["status"] == "ESTIMATED"
    if estimated:
        return finish("completed", "An effect was identified and estimated; read it with its assumptions and caveats.")
    if run.failures:
        return finish("failed", "A stage failed: " + run.failures[0]["reason"])
    return finish("abstained", "No effect estimate: " + run.abstentions[-1]["reason"] if run.abstentions
                  else "No effect estimate.")


def _finish(svc: TwinieService, run: _Run, res: dict[str, Any], status: str, headline: str, decision, title, now):
    est = (res.get("estimate") or {}).get("estimate")
    disc = res.get("discovery") or {}
    ident = (res.get("identification") or {}).get("identification")
    mc = res.get("memory_context") or {}
    assumptions = list(dict.fromkeys(
        (decision or {}).get("assumptions", []) + list((disc.get("report") or {}).get("assumptions", []))
        + list((ident or {}).get("assumptions", [])) + list((est or {}).get("assumptions", []))))
    limitations = list(dict.fromkeys(
        (decision or {}).get("limitations", []) + list((disc.get("report") or {}).get("limitations", []))
        + list((est or {}).get("limitations", [])) + list((res.get("estimate") or {}).get("known_caveats", []))))
    diag = ((res.get("diagnostics") or {}).get("conditional_slope"))
    if diag:
        limitations.append(diag["interpretation"])
    res.update({
        "status": status, "headline": headline, "stages": run.stages, "abstentions": run.abstentions,
        "failures": run.failures, "assumptions": assumptions, "limitations": limitations,
        "contradictions": mc.get("contradictions_with_current") or [],
        "setpoint_exogeneity_assumed": bool(disc.get("setpoint_exogeneity_assumed")),
        "user_confirmations": {"routing_decision_id": (decision or {}).get("decision_id"),
                               "routing_accepted": bool((decision or {}).get("accepted"))},
    })
    # ---- persistence: the chain as an ordinary saved investigation (feeds memory), plus this whole result
    persisted = {"investigation_id": None, "run_id": None, "errors": []}
    run.begin("persistence")
    if res.get("identification"):
        try:
            saved = svc.save_investigation(title or f"{res['treatment']} -> {res['outcome']}", res["dataset_id"],
                                           disc["report_id"], res["model_id"], res["identification"]["identification_id"],
                                           (res.get("estimate") or {}).get("estimate_id"),
                                           execution_run_id=run.recorder.run_id)
            persisted["investigation_id"] = res["investigation_id"] = saved["investigation_id"]
        except Exception as exc:  # noqa: BLE001 - report it; the result itself is still returned
            log.exception("Saving the investigation failed")
            persisted["errors"].append(f"investigation: {type(exc).__name__}: {exc}")
    run_id = run.recorder.run_id
    p_status, p_summary = ("failed" if persisted["errors"] else "ok"), ("; ".join(persisted["errors"]) or f"Saved as {run_id}.")
    run.recorder.end("persistence", p_status, p_summary)
    execution = run.recorder.finish(status if not persisted["errors"] else "failed" if status == "completed" else status,
                                    headline)
    body = {"run_id": run_id, "created_at": now(), "title": title, **res, "execution": execution,
            "persistence": {**persisted, "run_id": run_id},
            "stages": run.stages + [{"stage": "persistence", "status": p_status, "summary": p_summary}]}
    try:
        return svc.investigation_runs.add(body)
    except Exception as exc:  # noqa: BLE001 - the analysis is returned even when it cannot be stored
        log.exception("Saving the investigation run failed")
        persisted["errors"].append(f"run: {type(exc).__name__}: {exc}")
        return {**body, "run_id": None, "persistence": persisted, "integrity": "not_saved",
                "stages": run.stages + [{"stage": "persistence", "status": "failed",
                                         "summary": "; ".join(persisted["errors"])}]}
