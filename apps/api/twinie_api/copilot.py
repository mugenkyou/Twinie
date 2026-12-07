"""Server-side Gemini Investigation Copilot for Twinie.

Reads `GEMINI_API_KEY` and `TWINIE_GEMINI_MODEL` strictly from server environment
variables. Never exposes credentials to the frontend, API responses, or logs.
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any, Callable

from twinie.application.service import ServiceError, TwinieService

try:
    from google import genai
    from google.genai import types
    _GENAI_AVAILABLE = True
except ImportError:  # pragma: no cover - verified at runtime when extra is missing
    genai = None  # type: ignore[assignment]
    types = None  # type: ignore[assignment]
    _GENAI_AVAILABLE = False

log = logging.getLogger("twinie.copilot")
DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"

_SYSTEM_INSTRUCTION = """You are Twinie Investigation Copilot, an engineering and causal-inference assistant grounded strictly in the JSON investigation context supplied by Twinie's backend.

Scientific & Epistemic Rules (MANDATORY):
1. Ground every numeric claim, edge, adjustment set, NeuroRoute candidate/rejection, and stage timing strictly in the supplied INVESTIGATION_CONTEXT.
2. Never invent causal edges, p-values, confidence intervals, candidate counts, or execution timings.
3. Explicitly distinguish:
   - Association / correlation (e.g., conditional slopes across windows) vs. formal causal identification (PAG-GAC `IDENTIFIED`).
   - Simulator-only findings (`SIMULATOR_ONLY`) and engineer-declared conditional predictions (`ENGINEER_DECLARED`) vs. observational identification.
   - Abstentions (`ABSTAINED`, `UNSUPPORTED`, `INSUFFICIENT_INFORMATION`) and `SKIPPED` stages vs. zero effect or failures.
   - Edge marks with orientation_source `background_knowledge` (supplied by an assumption, e.g. setpoints exogenous) vs. marks learned from the data (`observational`). Never describe a supplied direction as discovered.
   - Unresolved PAG endpoints (`o->`, `o-o`, `--o`) vs. definite causal arrows (`-->`) or bidirected confounding (`<->`).
4. When the context lacks the requested dataset, stage output, or comparison record, clearly say so and explain what is missing or abstained.
5. Keep answers clear, direct, structured, and helpful to engineers investigating root causes."""


class CopilotConfigError(RuntimeError):
    """Raised when Gemini Copilot cannot run because server configuration or SDK is absent."""


class CopilotUpstreamError(RuntimeError):
    """Raised when the upstream Gemini API call fails without leaking credentials."""


def _configured_model() -> str:
    return (os.environ.get("TWINIE_GEMINI_MODEL") or "").strip() or DEFAULT_GEMINI_MODEL


def _api_key() -> str:
    return (os.environ.get("GEMINI_API_KEY") or "").strip()


def copilot_status() -> dict[str, Any]:
    """Return safe configuration readiness state without revealing secrets."""
    key_set = bool(_api_key())
    model = _configured_model()
    if not _GENAI_AVAILABLE:
        return {
            "configured": False,
            "sdk_available": False,
            "model": model,
            "message": "The google-genai SDK is not installed on the API server.",
        }
    if not key_set:
        return {
            "configured": False,
            "sdk_available": True,
            "model": model,
            "message": "Set GEMINI_API_KEY on the API server to enable Gemini Investigation Copilot.",
        }
    return {
        "configured": True,
        "sdk_available": True,
        "model": model,
        "message": f"Gemini Investigation Copilot ready ({model}).",
    }


def _summarize_routing(routing: dict[str, Any] | None) -> dict[str, Any] | None:
    if not routing:
        return None
    candidates = routing.get("candidates") or []
    return {
        "decision_id": routing.get("decision_id"),
        "router": routing.get("router"),
        "status": routing.get("status"),
        "selected_candidate": routing.get("selected_candidate"),
        "sufficiently_supported": routing.get("sufficiently_supported"),
        "support_reasons": routing.get("support_reasons"),
        "accepted": routing.get("accepted"),
        "candidates_evaluated": len(candidates),
        "candidates": [
            {
                "key": c.get("key"),
                "label": c.get("label"),
                "eligible": c.get("eligible"),
                "rank": c.get("rank"),
                "evidence_applies": c.get("evidence_applies"),
                "reasons": c.get("reasons"),
            }
            for c in candidates
        ],
        "rejected": routing.get("rejected"),
        "rationale": routing.get("rationale"),
        "assumptions": routing.get("assumptions"),
        "limitations": routing.get("limitations"),
    }


def _summarize_discovery(discovery: dict[str, Any] | None) -> dict[str, Any] | None:
    if not discovery:
        return None
    rep = discovery.get("report") or {}
    edges = rep.get("edges") or []
    return {
        "report_id": discovery.get("report_id"),
        "status": rep.get("status"),
        "algorithm": rep.get("algorithm"),
        "ci_test": rep.get("ci_test"),
        "n_rows_input": rep.get("n_rows_input"),
        "n_rows_used": rep.get("n_rows_used"),
        "setpoint_exogeneity_assumed": discovery.get("setpoint_exogeneity_assumed"),
        "edge_count": len(edges),
        "edges": [e.get("notation") for e in edges[:50]],
        "edge_orientation_sources": {f'{o["source"]}-{o["target"]}': o["orientation_source"]
                                     for o in (rep.get("edge_orientations") or [])[:50]},
        "assumptions": rep.get("assumptions"),
        "limitations": rep.get("limitations"),
    }


def _summarize_execution(execution: dict[str, Any] | None) -> dict[str, Any] | None:
    if not execution:
        return None
    return {
        "run_id": execution.get("run_id"),
        "overall_status": execution.get("overall_status"),
        "headline": execution.get("headline"),
        "duration_ms": execution.get("duration_ms"),
        "warnings": execution.get("warnings"),
        "abstentions": execution.get("abstentions"),
        "failures": execution.get("failures"),
        "stages": [
            {
                "stage_name": s.get("stage_name"),
                "status": s.get("status"),
                "duration_ms": s.get("duration_ms"),
                "summary": s.get("summary"),
                "skip_reason": s.get("skip_reason"),
                "error": s.get("error"),
                "warnings": s.get("warnings"),
            }
            for s in (execution.get("stages") or [])
        ],
    }


def _summarize_investigation(inv: dict[str, Any], linked_exec: dict[str, Any] | None = None) -> dict[str, Any]:
    out = {
        "investigation_id": inv.get("investigation_id"),
        "title": inv.get("title"),
        "created_at": inv.get("created_at"),
        "integrity": inv.get("integrity"),
        "treatment": inv.get("treatment"),
        "outcome": inv.get("outcome"),
        "identification": inv.get("identification"),
        "estimate": inv.get("estimate"),
        "discovery": _summarize_discovery(inv.get("discovery")),
        "data_quality": inv.get("data_quality"),
        "regime": inv.get("regime"),
    }
    if linked_exec is not None:
        out["execution"] = linked_exec
    return out


def build_copilot_context(
    service: TwinieService,
    *,
    dataset_id: str | None = None,
    run_id: str | None = None,
    investigation_id: str | None = None,
    compare_investigation_id: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build bounded JSON investigation context strictly from TwinieService records (never raw CSV rows)."""
    context: dict[str, Any] = {}
    summary: dict[str, Any] = {
        "dataset_id": dataset_id,
        "run_id": run_id,
        "investigation_id": investigation_id,
        "compare_investigation_id": compare_investigation_id,
    }

    run_record = None
    if run_id:
        try:
            run_record = service.get_investigation_run(run_id)
        except ServiceError as exc:
            if exc.kind != "not_found":
                raise
            active_exec = service.get_execution(run_id)
            if not dataset_id:
                dataset_id = active_exec.get("dataset_id")
            context["active_execution"] = _summarize_execution(active_exec)
        if run_record is not None:
            if not dataset_id:
                dataset_id = run_record.get("dataset_id")
            if not investigation_id and run_record.get("investigation_id"):
                investigation_id = run_record.get("investigation_id")
            context["active_run"] = {
                "run_id": run_record.get("run_id"),
                "status": run_record.get("status"),
                "headline": run_record.get("headline"),
                "treatment": run_record.get("treatment"),
                "outcome": run_record.get("outcome"),
                "quality": run_record.get("quality"),
                "regime": run_record.get("regime"),
                "routing": _summarize_routing(run_record.get("routing")),
                "discovery": _summarize_discovery(run_record.get("discovery")),
                "graph_uncertainty": run_record.get("graph_uncertainty"),
                "identification": (run_record.get("identification") or {}).get("identification"),
                "estimate": run_record.get("estimate"),
                "diagnostics": run_record.get("diagnostics"),
                "simulation": run_record.get("simulation"),
                "memory_context": run_record.get("memory_context"),
                "assumptions": run_record.get("assumptions"),
                "limitations": run_record.get("limitations"),
                "execution": _summarize_execution(run_record.get("execution")),
            }

    if dataset_id:
        try:
            context["dataset"] = service.describe_dataset(dataset_id)
        except ServiceError as exc:
            if exc.kind == "not_found" and not (run_id or investigation_id):
                raise
            context["dataset_note"] = f"Dataset {dataset_id} is not loaded in active memory (saved records remain available)."
        try:
            context["latest_quality"] = service.latest_quality(dataset_id)
        except ServiceError:
            pass
        try:
            context["latest_regime"] = service.latest_regime(dataset_id)
        except ServiceError:
            pass
        try:
            eg_list = service.context.list_engineer_graphs(dataset_id)
            if eg_list:
                context["engineer_graphs"] = [
                    {"graph_id": g["graph_id"], "version": g["version"], "author": g["author"], "edges": g["edges"]}
                    for g in eg_list[:5]
                ]
        except ServiceError:
            pass

    if investigation_id:
        inv = service.get_investigation(investigation_id)
        linked_exec = None
        if inv.get("execution_run_id"):
            try:
                linked_exec = _summarize_execution(service.get_execution(inv["execution_run_id"]))
            except ServiceError:
                linked_exec = None
        context["saved_investigation"] = _summarize_investigation(inv, linked_exec)
        if compare_investigation_id and compare_investigation_id != investigation_id:
            context["comparison"] = service.compare_investigations(investigation_id, compare_investigation_id)
    elif compare_investigation_id:
        context["compared_investigation"] = _summarize_investigation(service.get_investigation(compare_investigation_id))

    recent_saved = service.list_investigations()[:8]
    if recent_saved:
        context["recent_saved_investigations"] = [
            {
                "investigation_id": item.get("investigation_id"),
                "title": item.get("title"),
                "treatment": item.get("treatment"),
                "outcome": item.get("outcome"),
                "identification_status": item.get("identification_status"),
                "estimate_status": item.get("estimate_status"),
                "created_at": item.get("created_at"),
            }
            for item in recent_saved
        ]

    summary.update({
        "dataset_id": dataset_id,
        "investigation_id": investigation_id,
        "has_active_run": bool(run_record),
        "has_saved_investigation": bool(investigation_id),
        "has_comparison": "comparison" in context,
    })
    return context, summary


def ask_copilot(
    service: TwinieService,
    *,
    question: str,
    dataset_id: str | None = None,
    run_id: str | None = None,
    investigation_id: str | None = None,
    compare_investigation_id: str | None = None,
    history: list[dict[str, str]] | None = None,
    client_factory: Callable[[str], Any] | None = None,
) -> dict[str, Any]:
    """Generate a grounded Gemini answer strictly from Twinie's backend investigation state."""
    key = _api_key()
    model = _configured_model()
    if not _GENAI_AVAILABLE:
        raise CopilotConfigError("The google-genai SDK is not installed on the API server.")
    if not key:
        raise CopilotConfigError("Gemini Investigation Copilot is not configured. Set GEMINI_API_KEY on the API server.")

    context, ctx_summary = build_copilot_context(
        service,
        dataset_id=dataset_id,
        run_id=run_id,
        investigation_id=investigation_id,
        compare_investigation_id=compare_investigation_id,
    )

    history_lines = []
    for turn in (history or [])[-12:]:
        role = "Engineer" if turn.get("role") == "user" else "Copilot"
        content = str(turn.get("content") or "").strip()
        if content:
            history_lines.append(f"{role}: {content}")

    prompt = (
        "INVESTIGATION_CONTEXT (authoritative JSON from Twinie):\n"
        + json.dumps(context, sort_keys=True, default=str)
        + ("\n\nPRIOR_CONVERSATION:\n" + "\n".join(history_lines) if history_lines else "")
        + f"\n\nCURRENT_QUESTION:\n{question.strip()}"
    )

    try:
        client = client_factory(key) if client_factory is not None else genai.Client(api_key=key)
        cfg = types.GenerateContentConfig(system_instruction=_SYSTEM_INSTRUCTION, temperature=0.2) if types else None
        resp = client.models.generate_content(model=model, contents=prompt, config=cfg)
        answer = (getattr(resp, "text", None) or "").strip()
    except Exception as exc:  # noqa: BLE001 - sanitize secret values before reporting upstream error
        msg = str(exc)
        if key and key in msg:
            msg = msg.replace(key, "[REDACTED]")
        log.warning("Gemini Copilot request failed (%s): %s", type(exc).__name__, msg)
        raise CopilotUpstreamError(f"Gemini request failed ({type(exc).__name__}).") from exc

    if not answer:
        raise CopilotUpstreamError("Gemini returned an empty response.")

    return {
        "answer": answer,
        "model": model,
        "context_summary": ctx_summary,
    }
