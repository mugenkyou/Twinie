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
import os
from pathlib import Path
from typing import Iterator, Optional

from fastapi import FastAPI, File, HTTPException, Query, UploadFile

from twinie import __version__ as TWINIE_VERSION
from twinie.application.service import ServiceError, TwinieService
from twinie.memory.models import ClaimView, Contradiction, Evidence

from . import schemas as S

_STATUS = {"not_found": 404, "invalid": 400, "too_large": 413}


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
    app.state.service = service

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

    @app.post("/api/datasets/upload", response_model=S.DatasetSummary)
    def upload_csv(file: UploadFile = File(...)):
        with _service_errors():
            return service.load_csv_bytes(file.filename or "", file.file.read(max_upload_bytes + 1), max_upload_bytes)

    @app.post("/api/datasets/{dataset_id}/windows", response_model=S.DatasetSummary)
    def create_window(dataset_id: str, req: S.WindowRequest):
        with _service_errors():
            return service.create_window(dataset_id, req.start, req.end, req.label)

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

    @app.post("/api/discovery", response_model=S.DiscoveryResult)
    def discover(req: S.DiscoveryRequest):
        config = req.model_dump(exclude={"dataset_id", "acknowledge_setpoint_exogeneity", "routing_decision_id"})
        with _service_errors():
            return service.discover(req.dataset_id, config, req.acknowledge_setpoint_exogeneity, req.routing_decision_id)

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

    # ------------------------------------------------------------------ investigations
    @app.post("/api/investigations", response_model=S.Investigation)
    def save_investigation(req: S.InvestigationRequest):
        with _service_errors():
            return service.save_investigation(**req.model_dump())

    @app.get("/api/investigations", response_model=list[S.InvestigationSummary])
    def list_investigations():
        return service.list_investigations()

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

    return app


app = create_app()
