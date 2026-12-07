"""Twinie HTTP API: a thin adapter over twinie.application.TwinieService.

The MCP server (twinie.integrations.mcp.server) wraps the same service, so validation, discovery,
identification, estimation, abstention and investigation persistence have one implementation.
Routes only map HTTP requests to service calls and ServiceError kinds to status codes.

Execution: handlers are plain `def`, so Starlette runs them in its worker threadpool and the event loop
is never blocked. A request still waits until its analysis finishes (no job queue, progress or cancel);
FCI/KCI on large samples can take minutes. Session artifacts are in memory and are lost on restart;
saved investigations are write-once JSON files on disk and stay readable after a restart.

Run: uvicorn twinie_api.main:app --app-dir apps/api --host 127.0.0.1 --port 8000
"""
from __future__ import annotations

from contextlib import contextmanager
import json
import math
import os
import time
from pathlib import Path
from typing import Any, Iterator, Optional

from fastapi import FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from twinie import __version__ as TWINIE_VERSION
from twinie.application.service import ServiceError, TwinieService
from twinie.context.spec import DatasetSpec
from twinie.memory.models import ClaimView, Contradiction, Evidence

from . import copilot as C
from . import schemas as S

_STATUS = {"not_found": 404, "invalid": 400, "too_large": 413, "busy": 429}
_DEFAULT_CORS_ORIGINS = (
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    "http://127.0.0.1:4173",
    "http://localhost:4173",
)


def _cors_settings() -> tuple[list[str], Optional[str]]:
    raw = os.environ.get("TWINIE_CORS_ORIGINS")
    if raw is None:
        origins = list(_DEFAULT_CORS_ORIGINS)
    else:
        origins = [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]
    origin_regex = (os.environ.get("TWINIE_CORS_ORIGIN_REGEX") or "").strip() or None
    return origins, origin_regex


@contextmanager
def _service_errors() -> Iterator[None]:
    """Return the service's own message with the matching HTTP status."""
    try:
        yield
    except ServiceError as exc:
        raise HTTPException(_STATUS[exc.kind], str(exc)) from exc


def create_app(data_dir: Optional[Path] = None, max_upload_bytes: Optional[int] = None) -> FastAPI:
    max_upload_bytes = max_upload_bytes or int(float(os.environ.get("TWINIE_MAX_UPLOAD_MB", "25")) * 2**20)
    service = TwinieService(data_dir)
    app = FastAPI(title="Twinie API", version=TWINIE_VERSION,
                  description="Industrial causal intelligence: telemetry, discovery, identification, estimation.")
    origins, origin_regex = _cors_settings()
    if origins or origin_regex:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_origin_regex=origin_regex,
            allow_credentials=False,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    app.state.service = service

    @app.exception_handler(RequestValidationError)
    def _validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
        def _clean(obj: Any) -> Any:
            if isinstance(obj, float):
                return obj if math.isfinite(obj) else repr(obj)
            if isinstance(obj, dict):
                return {k: _clean(v) for k, v in obj.items()}
            if isinstance(obj, (list, tuple)):
                return [_clean(v) for v in obj]
            return obj

        detail = _clean(
            jsonable_encoder(
                exc.errors(),
                custom_encoder={float: lambda v: v if math.isfinite(v) else repr(v)},
            )
        )
        return JSONResponse(status_code=422, content={"detail": detail})

    # ------------------------------------------------------------------ system
    @app.get("/api/health", response_model=S.Health)
    def health():
        return {"status": "ok", "service": "twinie-api", "version": TWINIE_VERSION, **service.health()}

    # ------------------------------------------------------------------ telemetry
    @app.get("/api/datasets", response_model=list[S.DatasetSummary])
    def list_datasets():
        return service.list_datasets()

    @app.get("/api/datasets/{dataset_id}", response_model=S.DatasetSummary)
    def get_dataset(dataset_id: str):
        with _service_errors():
            return service.get_dataset(dataset_id)

    @app.get("/api/datasets/{dataset_id}/summary", response_model=S.DatasetDescription)
    def describe_dataset(dataset_id: str):
        with _service_errors():
            return service.describe_dataset(dataset_id)

    @app.post("/api/datasets/simulator", response_model=S.DatasetSummary)
    def load_simulator(req: S.SimulatorRequest):
        with _service_errors():
            return service.load_simulator(req.sample_count, req.seed)

    @app.get("/api/scenarios/factory-cooling-failure")
    def factory_scenario_card():
        with _service_errors():
            return service.scenario_card()

    @app.post("/api/scenarios/factory-cooling-failure", response_model=S.DatasetSummary)
    def load_factory_scenario(req: S.ScenarioRequest):
        with _service_errors():
            return service.load_factory_scenario(req.seed)

    @app.post("/api/hypotheses")
    def hypotheses(req: S.HypothesesRequest):
        with _service_errors():
            return service.hypotheses(req.dataset_id, req.report_id, req.outcome, req.identification_id, req.estimate_id)

    @app.get("/api/investigations/{investigation_id}/hypotheses")
    def investigation_hypotheses(investigation_id: str):
        with _service_errors():
            return service.investigation_hypotheses(investigation_id)

    @app.post("/api/datasets/upload", response_model=S.DatasetSummary)
    def upload_csv(file: UploadFile = File(...), time_column: Optional[str] = Form(None), timezone: str = Form("UTC"),
                   generic: bool = Form(False)):
        with _service_errors():
            return service.load_csv_bytes(file.filename or "", file.file.read(max_upload_bytes + 1), max_upload_bytes,
                                          time_column or None, timezone, generic)

    @app.post("/api/datasets/{dataset_id}/windows", response_model=S.DatasetSummary)
    def create_window(dataset_id: str, req: S.WindowRequest):
        with _service_errors():
            return service.create_window(dataset_id, req.start, req.end, req.label)

    @app.post("/api/datasets/{dataset_id}/simulations")
    def simulate_intervention(dataset_id: str, req: S.SimulationRequest):
        with _service_errors():
            return service.simulate_intervention(dataset_id, req.control_variable, req.intervention_value,
                                                 req.sample_count, req.seed)

    # ------------------------------------------------------------------ dataset context (specification)
    @app.post("/api/datasets/{dataset_id}/specification")
    def attach_specification(dataset_id: str, spec: DatasetSpec):
        with _service_errors():
            return service.context.attach_specification(dataset_id, spec.model_dump())

    @app.get("/api/datasets/{dataset_id}/specification")
    def get_specification(dataset_id: str):
        with _service_errors():
            record = service.context.get_specification(dataset_id)
            if record is None:
                raise HTTPException(404, f"Dataset {dataset_id!r} has no specification.")
            return record

    @app.get("/api/datasets/{dataset_id}/capabilities")
    def capabilities(dataset_id: str):
        with _service_errors():
            return service.context.assess(dataset_id)

    # ------------------------------------------------------------------ dataset context (operational events)
    @app.post("/api/datasets/{dataset_id}/events")
    def ingest_events(dataset_id: str, req: S.EventsRequest):
        with _service_errors():
            return service.context.ingest_events(dataset_id, req.events, req.source, req.timezone)

    @app.post("/api/datasets/{dataset_id}/events/upload")
    def upload_events(dataset_id: str, file: UploadFile = File(...), source: str = Form(...), timezone: Optional[str] = Form(None)):
        with _service_errors():
            raw = file.file.read(max_upload_bytes + 1)
            if len(raw) > max_upload_bytes:
                raise ServiceError(f"Events CSV exceeds the {max_upload_bytes}-byte upload limit.", "too_large")
            return service.context.ingest_events_csv(dataset_id, raw, source, timezone or None)

    @app.get("/api/datasets/{dataset_id}/events")
    def list_event_sets(dataset_id: str):
        with _service_errors():
            return service.context.list_event_sets(dataset_id)

    @app.get("/api/events/{event_set_id}")
    def get_event_set(event_set_id: str):
        with _service_errors():
            return service.context.get_event_set(event_set_id)

    @app.post("/api/datasets/{dataset_id}/events/{event_set_id}/align")
    def align_events(dataset_id: str, event_set_id: str):
        with _service_errors():
            return service.context.align_events(dataset_id, event_set_id)

    # ------------------------------------------------------------------ dataset context (graph snapshots)
    @app.post("/api/datasets/{dataset_id}/snapshots")
    def create_snapshot(dataset_id: str, req: S.SnapshotRequest):
        with _service_errors():
            return service.context.create_snapshot(dataset_id, req.report_id, req.label, req.investigation_id)

    @app.get("/api/datasets/{dataset_id}/snapshots")
    def list_snapshots(dataset_id: str):
        with _service_errors():
            return service.context.list_snapshots(dataset_id)

    @app.get("/api/snapshots/{snapshot_id}")
    def get_snapshot(snapshot_id: str):
        with _service_errors():
            return service.context.get_snapshot(snapshot_id)

    @app.post("/api/snapshots/{snapshot_id}/stability")
    def snapshot_stability(snapshot_id: str, req: S.StabilityRequest):
        with _service_errors():
            return service.context.compute_stability(snapshot_id, req.seeds)

    @app.post("/api/snapshots/compare")
    def compare_snapshots(req: S.SnapshotCompareRequest):
        with _service_errors():
            return service.context.compare(req.baseline_id, req.other_id)

    # ------------------------------------------------------------------ dataset context (recommendations)
    @app.post("/api/datasets/{dataset_id}/recommendations")
    def recommend(dataset_id: str, req: S.RecommendationRequest):
        with _service_errors():
            return service.context.recommend(dataset_id, req.treatment, req.outcome, req.candidates, req.goal,
                                             req.constraints, req.identification_id, req.baseline_value,
                                             req.single_regime_confirmed, req.temporal_continuity_confirmed)

    @app.get("/api/recommendations/{recommendation_id}")
    def get_recommendation(recommendation_id: str):
        with _service_errors():
            return service.context.get_recommendation(recommendation_id)

    @app.post("/api/recommendations/{recommendation_id}/decision")
    def decide_recommendation(recommendation_id: str, req: S.RecommendationDecision):
        with _service_errors():
            return service.context.decide_recommendation(recommendation_id, req.decision, req.decided_by, req.note)

    @app.get("/api/datasets/{dataset_id}/preview", response_model=S.DatasetPreview)
    def preview(dataset_id: str, offset: int = Query(0, ge=0), limit: int = Query(25, ge=1, le=200),
                points: int = Query(400, ge=10, le=2000)):
        with _service_errors():
            return service.preview(dataset_id, offset, limit, points)

    @app.post("/api/datasets/{dataset_id}/quality")
    def assess_quality(dataset_id: str, req: S.QualityRequest = S.QualityRequest()):
        with _service_errors():
            return service.assess_quality(dataset_id, **req.model_dump())

    @app.get("/api/datasets/{dataset_id}/quality")
    def latest_quality(dataset_id: str):
        with _service_errors():
            return service.latest_quality(dataset_id)

    @app.post("/api/datasets/{dataset_id}/regime")
    def assess_regime(dataset_id: str, req: S.RegimeRequest):
        with _service_errors():
            return service.assess_regime(dataset_id, **req.model_dump())

    @app.get("/api/datasets/{dataset_id}/regime")
    def latest_regime(dataset_id: str):
        with _service_errors():
            return service.latest_regime(dataset_id)

    # ------------------------------------------------------------------ routing and discovery
    @app.post("/api/routing/discovery", response_model=S.RouteDecision)
    def route(req: S.RoutingRequest):
        with _service_errors():
            return service.route(req.dataset_id, req.setpoints_exogenous_confirmed, req.treatment, req.outcome)

    @app.get("/api/routing/decisions", response_model=list[S.RouteDecision])
    def list_routing_decisions(dataset_id: Optional[str] = None, limit: int = 50):
        with _service_errors():
            return service.list_routing_decisions(dataset_id, limit)

    @app.get("/api/routing/decisions/{decision_id}", response_model=S.RouteDecision)
    def get_routing_decision(decision_id: str):
        with _service_errors():
            return service.get_routing_decision(decision_id)

    @app.post("/api/routing/decisions/{decision_id}/accept", response_model=S.RouteDecision)
    def accept_routing_decision(decision_id: str, req: S.AcceptRouteRequest):
        with _service_errors():
            return service.accept_routing_decision(decision_id, req.acknowledge_setpoint_exogeneity)

    # ------------------------------------------------------------------ unified investigation
    @app.post("/api/investigate", response_model=S.InvestigationRun)
    def investigate(req: S.InvestigateRequest):
        opts = req.model_dump(exclude={"dataset_id", "treatment", "outcome"})
        with _service_errors():
            return service.investigate(req.dataset_id, req.treatment, req.outcome, **opts)

    @app.get("/api/investigate/runs", response_model=list[S.InvestigationRunSummary])
    def list_investigation_runs(dataset_id: Optional[str] = None, limit: int = 50):
        with _service_errors():
            return service.list_investigation_runs(dataset_id, limit)

    @app.get("/api/investigate/runs/{run_id}", response_model=S.InvestigationRun)
    def get_investigation_run(run_id: str):
        with _service_errors():
            return service.get_investigation_run(run_id)

    # ------------------------------------------------------------------ live execution (Server-Sent Events)
    @app.post("/api/executions/start")
    def start_execution(req: S.InvestigateRequest):
        opts = req.model_dump(exclude={"dataset_id", "treatment", "outcome"})
        with _service_errors():
            return service.start_execution(req.dataset_id, req.treatment, req.outcome, **opts)

    @app.get("/api/executions")
    def list_executions(limit: int = 50):
        with _service_errors():
            return service.list_executions(limit)

    @app.get("/api/executions/{run_id}")
    def get_execution(run_id: str):
        with _service_errors():
            return service.get_execution(run_id)

    @app.get("/api/executions/{run_id}/events")
    def execution_events(run_id: str, after: int = Query(0, ge=0)):
        with _service_errors():
            return service.execution_events(run_id, after)

    @app.get("/api/executions/{run_id}/stream")
    def stream_execution(run_id: str, after: int = Query(0, ge=0), last_event_id: Optional[str] = Header(None)):
        """Server-Sent Events of the run's real events. `Last-Event-ID` (or ?after=) resumes without duplicates."""
        with _service_errors():
            service.get_execution(run_id)
        try:
            cursor = max(after, int(last_event_id)) if last_event_id else after
        except ValueError:
            cursor = after

        def gen() -> Iterator[str]:
            nonlocal cursor
            idle = 0.0
            while idle < 1800:
                events = service.execution_events(run_id, cursor)
                for e in events:
                    cursor = e["sequence"]
                    yield f"id: {cursor}\nevent: execution\ndata: {json.dumps(e)}\n\n"
                rec = service.get_execution(run_id)
                if rec["overall_status"] != "RUNNING":
                    for e in service.execution_events(run_id, cursor):
                        cursor = e["sequence"]
                        yield f"id: {cursor}\nevent: execution\ndata: {json.dumps(e)}\n\n"
                    yield "event: end\ndata: {}\n\n"
                    return
                idle = 0.0 if events else idle + 0.25
                if idle and idle % 15 == 0:  # a write is the only way to notice a client that went away
                    yield ": keepalive\n\n"
                time.sleep(0.25)

        return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

    # ------------------------------------------------------------------ replay laboratory and operational metrics
    @app.post("/api/experiments")
    def run_experiment(req: S.ExperimentRequest):
        with _service_errors():
            from twinie.evaluation.replay import run_experiment as run
            return run(service, req.mode, req.run_id, req.other_run_id)

    @app.get("/api/experiments")
    def list_experiments(limit: int = 50):
        with _service_errors():
            return service.list_experiments(limit)

    @app.get("/api/experiments/{experiment_id}")
    def get_experiment(experiment_id: str):
        with _service_errors():
            return service.get_experiment(experiment_id)

    @app.get("/api/metrics/operations")
    def operational_metrics():
        from twinie.evaluation.replay import operational_metrics as om
        return om(service)

    @app.post("/api/discovery", response_model=S.DiscoveryResult)
    def discover(req: S.DiscoveryRequest):
        config = req.model_dump(exclude={"dataset_id", "acknowledge_setpoint_exogeneity", "routing_decision_id",
                                         "known_boundary_positions"})
        with _service_errors():
            return service.discover(req.dataset_id, config, req.acknowledge_setpoint_exogeneity, req.routing_decision_id,
                                    known_boundary_positions=req.known_boundary_positions)

    @app.get("/api/reports", response_model=list[S.DiscoveryResult])
    def list_reports():
        return service.list_reports()

    @app.get("/api/reports/{report_id}", response_model=S.DiscoveryResult)
    def get_report(report_id: str):
        with _service_errors():
            return service.get_report(report_id)

    # ------------------------------------------------------------------ SCM, identification, estimation
    @app.post("/api/models", response_model=S.ModelResult)
    def build_model(req: S.ModelRequest):
        with _service_errors():
            return service.build_model(req.dataset_id, req.report_id)

    @app.post("/api/identifications", response_model=S.IdentificationResult)
    def identify(req: S.IdentificationRequest):
        with _service_errors():
            return service.identify(**req.model_dump())

    @app.post("/api/estimates", response_model=S.EstimateResult)
    def estimate(req: S.EstimateRequest):
        with _service_errors():
            return service.estimate(**req.model_dump())

    @app.post("/api/counterfactuals", response_model=S.CounterfactualResult, response_model_exclude_unset=True)
    def fit_counterfactual(req: S.CounterfactualRequest):
        with _service_errors():
            return service.fit_counterfactual(**req.model_dump())

    @app.get("/api/counterfactuals/{counterfactual_id}", response_model=S.CounterfactualResult, response_model_exclude_unset=True)
    def get_counterfactual(counterfactual_id: str):
        with _service_errors():
            return service.get_counterfactual(counterfactual_id)

    # ------------------------------------------------------------------ investigations
    @app.post("/api/investigations", response_model=S.Investigation)
    def save_investigation(req: S.InvestigationRequest):
        with _service_errors():
            return service.save_investigation(**req.model_dump())

    @app.get("/api/investigations", response_model=list[S.InvestigationSummary])
    def list_investigations(q: Optional[str] = Query(default=None, max_length=200)):
        with _service_errors():
            return service.list_investigations(q)

    @app.post("/api/investigations/compare")
    def compare_investigations(req: S.CompareRequest):
        with _service_errors():
            return service.compare_investigations(req.investigation_a, req.investigation_b)

    @app.get("/api/investigations/{investigation_id}", response_model=S.Investigation)
    def get_investigation(investigation_id: str):
        with _service_errors():
            return service.get_investigation(investigation_id)

    # ------------------------------------------------------------------ causal memory (advisory, Phase 4)
    @app.get("/api/memory/claims", response_model=S.MemorySearchResult)
    def search_memory(treatment: Optional[str] = None, outcome: Optional[str] = None,
                      variables: Optional[str] = Query(None, description="Comma-separated variable names"),
                      status: Optional[str] = None, dataset_id: Optional[str] = None,
                      limit: int = Query(50, ge=1, le=200)):
        names = [v.strip() for v in variables.split(",") if v.strip()] if variables else None
        with _service_errors():
            return service.memory_search(treatment, outcome, names, status, dataset_id, limit)

    @app.get("/api/memory/claims/{claim_id}", response_model=ClaimView)
    def get_claim(claim_id: str, dataset_id: Optional[str] = None):
        with _service_errors():
            return service.memory_claim(claim_id, dataset_id)

    @app.post("/api/memory/claims/{claim_id}/reviews", response_model=ClaimView)
    def review_claim(claim_id: str, req: S.ClaimReviewRequest):
        with _service_errors():
            return service.review_claim(claim_id, req.status, req.reason)

    @app.get("/api/memory/evidence", response_model=list[Evidence])
    def list_evidence(claim_id: Optional[str] = None):
        return service.memory_evidence(claim_id)

    @app.get("/api/memory/contradictions", response_model=list[Contradiction])
    def list_contradictions():
        return service.memory_contradictions()

    # ------------------------------------------------------------------ engineer-declared DAGs & conditional predictions
    @app.post("/api/datasets/{dataset_id}/engineer-graphs")
    def register_engineer_graph(dataset_id: str, req: S.EngineerGraphRequest):
        with _service_errors():
            return service.context.register_engineer_graph(
                dataset_id,
                version=req.version,
                variables=req.variables,
                edges=[e.model_dump() for e in req.edges],
                author=req.author,
                source_reference=req.source_reference,
                assumptions=req.assumptions,
                graph_id=req.graph_id,
            )

    @app.get("/api/datasets/{dataset_id}/engineer-graphs")
    def list_engineer_graphs(dataset_id: str):
        with _service_errors():
            return service.context.list_engineer_graphs(dataset_id)

    @app.get("/api/engineer-graphs/{graph_id}")
    def get_engineer_graph(graph_id: str):
        with _service_errors():
            return service.context.get_engineer_graph(graph_id)

    @app.post("/api/datasets/{dataset_id}/engineer-graphs/{graph_id}/conditional-predictions")
    def predict_conditional(dataset_id: str, graph_id: str, req: S.ConditionalPredictionRequest):
        with _service_errors():
            return service.context.predict_conditional(
                dataset_id,
                graph_id,
                treatment=req.treatment,
                outcome=req.outcome,
                baseline_value=req.baseline_value,
                target_value=req.target_value,
                single_regime_confirmed=req.single_regime_confirmed,
                temporal_continuity_confirmed=req.temporal_continuity_confirmed,
                seed=req.seed,
            )

    @app.get("/api/datasets/{dataset_id}/conditional-predictions")
    def list_conditional_predictions(dataset_id: str):
        with _service_errors():
            return service.context.list_conditional_predictions(dataset_id)

    @app.get("/api/conditional-predictions/{prediction_id}")
    def get_conditional_prediction(prediction_id: str):
        with _service_errors():
            return service.context.get_conditional_prediction(prediction_id)

    # ------------------------------------------------------------------ Gemini investigation copilot (server-side only)
    @app.get("/api/copilot/status")
    def copilot_status():
        return C.copilot_status()

    @app.post("/api/copilot/chat")
    def copilot_chat(req: S.CopilotChatRequest):
        with _service_errors():
            try:
                return C.ask_copilot(
                    service,
                    question=req.question,
                    dataset_id=req.dataset_id,
                    run_id=req.run_id,
                    investigation_id=req.investigation_id,
                    compare_investigation_id=req.compare_investigation_id,
                    history=[t.model_dump() for t in req.history],
                )
            except C.CopilotConfigError as exc:
                raise HTTPException(503, str(exc)) from exc
            except C.CopilotUpstreamError as exc:
                raise HTTPException(502, str(exc)) from exc

    return app


app = create_app()
