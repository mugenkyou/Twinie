"""Typed request/response contracts. Engine result models mirror the engine's own to_dict() output.

The TypeScript mirror is apps/web/src/api/types.ts; keep the two in step.
"""
from __future__ import annotations

from typing import Annotated, Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, StrictBool, StrictFloat, StrictInt, StringConstraints, model_validator

from twinie.memory.models import ClaimView, MemoryContext
from twinie.engine.evidence import EvidenceClass

HandleStr = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_]{1,64}$")]
StrictFiniteFloat = Annotated[StrictFloat, Field(allow_inf_nan=False)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ------------------------------------------------------------------ datasets
class DatasetSummary(BaseModel):
    dataset_id: str
    source: Literal["simulator", "csv_upload", "window"]
    label: Optional[str]
    parent_dataset_id: Optional[str]
    window: Optional[dict[str, int]]  # {"start": .., "end": ..} rows of the parent, half-open
    row_count: int
    columns: list[str]
    dtypes: dict[str, str]
    missing: dict[str, int]
    dataset_fingerprint: str
    synthetic: bool
    created_at: str
    schema_kind: str = "factory"  # "generic" only when loaded with the explicit generic option
    time_axis: Optional[dict[str, Any]] = None  # present when the CSV was loaded with a time column
    scenario: Optional[dict[str, Any]] = None  # present for the guided factory scenario (metadata only, never ground truth)


class SimulatorRequest(_Strict):
    sample_count: Optional[StrictInt] = Field(default=None, gt=0, le=100_000)
    seed: Optional[StrictInt] = Field(default=None, ge=0)


class EventsRequest(_Strict):
    source: str = Field(min_length=1, max_length=200)  # provenance, e.g. "maintenance system export"
    timezone: Optional[str] = Field(default=None, max_length=64)  # for naive timestamps; default: the specification's
    events: list[dict[str, Any]] = Field(min_length=1, max_length=10_000)


class ScenarioRequest(_Strict):
    seed: Optional[StrictInt] = Field(default=None, ge=0)  # omit for the shipped canonical telemetry


class HypothesesRequest(_Strict):
    dataset_id: HandleStr
    report_id: HandleStr
    outcome: HandleStr
    identification_id: Optional[HandleStr] = None
    estimate_id: Optional[HandleStr] = None


class SnapshotRequest(_Strict):
    report_id: HandleStr
    label: Optional[str] = Field(default=None, min_length=1, max_length=120)
    investigation_id: Optional[HandleStr] = None


class StabilityRequest(_Strict):
    seeds: Optional[list[StrictInt]] = Field(default=None, min_length=2, max_length=10)


class SnapshotCompareRequest(_Strict):
    baseline_id: HandleStr
    other_id: HandleStr


class RecommendationRequest(_Strict):
    treatment: HandleStr
    outcome: HandleStr
    candidates: list[StrictFiniteFloat] = Field(min_length=1, max_length=5)
    goal: dict[str, Any]  # {"direction": "increase"|"decrease", "min_change": > 0}
    constraints: Optional[dict[str, Any]] = None  # allowed_direction, max_step, cost_per_unit, reversible
    identification_id: Optional[HandleStr] = None  # required for a real-data recommendation
    baseline_value: Optional[StrictFiniteFloat] = None
    single_regime_confirmed: StrictBool = False
    temporal_continuity_confirmed: StrictBool = False


class RecommendationDecision(_Strict):
    decision: Literal["approve", "reject"]
    decided_by: str = Field(min_length=1, max_length=80)
    note: Optional[str] = Field(default=None, max_length=500)


class SimulationRequest(_Strict):
    control_variable: str = Field(min_length=1, max_length=64)
    intervention_value: StrictFiniteFloat
    sample_count: Optional[StrictInt] = Field(default=None, gt=0, le=100_000)
    seed: Optional[StrictInt] = Field(default=None, ge=0)


class WindowRequest(_Strict):
    start: StrictInt = Field(ge=0)
    end: StrictInt = Field(gt=0)
    label: Optional[str] = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def _ordered(self) -> "WindowRequest":
        if self.start >= self.end:
            raise ValueError("start must be < end.")
        return self


class DatasetPreview(BaseModel):
    dataset_id: str
    offset: int
    rows: list[dict[str, Any]]  # head rows, raw values
    series: dict[str, list[Optional[float]]]  # evenly strided values across the whole dataset
    series_stride: int


class QualityRequest(_Strict):
    min_observations: Optional[StrictInt] = None
    constant_window: Optional[StrictInt] = None
    stale_repeat_threshold: Optional[StrictInt] = None


class RegimeRequest(_Strict):
    reference_start: StrictInt
    reference_end: StrictInt
    current_start: StrictInt
    current_end: StrictInt


# ------------------------------------------------------------------ routing
class RoutingRequest(_Strict):
    dataset_id: HandleStr
    setpoints_exogenous_confirmed: StrictBool = False
    # optional question: focuses the memory context and adds known estimate caveats
    treatment: Optional[HandleStr] = None
    outcome: Optional[HandleStr] = None


class RoutingCandidate(BaseModel):
    key: str
    label: str
    config: dict[str, Any]
    eligible: bool
    reasons: list[str]
    assumptions: list[str]
    evidence: Optional[dict[str, Any]]
    evidence_applies: bool
    rank: Optional[int]
    rank_key: Optional[list[int]]  # ordered rule keys, not a probability


class RouteDecision(BaseModel):
    decision_id: str
    created_at: str
    dataset_id: str
    router: str
    adaptive: bool
    status: Literal["recommended", "needs_input", "abstained"]
    selected: Optional[dict[str, Any]]
    selected_candidate: Optional[str]
    sufficiently_supported: bool
    support_reasons: list[str]
    rationale: list[str]
    candidates: list[RoutingCandidate]
    rejected: list[dict[str, str]]
    assumptions: list[str]
    assumptions_to_confirm: list[str]
    missing_inputs: list[str]
    limitations: list[str]
    warnings: list[str]
    estimation_pathway: Optional[str]
    evidence: str
    score_note: str
    fixed_router_selected: Optional[dict[str, Any]]
    inputs: dict[str, Any]
    memory: dict[str, Any]
    acceptances: list[dict[str, Any]]
    outcomes: list[dict[str, Any]]
    accepted: bool
    record_version: Optional[int] = None
    integrity_sha256: Optional[str] = None
    integrity: Optional[str] = None


class AcceptRouteRequest(_Strict):
    acknowledge_setpoint_exogeneity: StrictBool = False


# ------------------------------------------------------------------ discovery
class DiscoveryRequest(_Strict):
    dataset_id: HandleStr
    algorithm: Literal["fci", "pc"] = "fci"
    ci_test: Literal["kci", "fisherz", "fisherz_power"] = "kci"
    alpha: StrictFiniteFloat = 0.05
    max_samples: StrictInt = 400
    seed: StrictInt = 42
    min_detectable_effect: StrictFiniteFloat = 0.05
    effective_sample_size: StrictBool = True
    enforce_setpoint_tiers: StrictBool = False
    # Must be true whenever enforce_setpoint_tiers is: the assumption is never enabled silently.
    acknowledge_setpoint_exogeneity: StrictBool = False
    # An accepted routing decision to record this run's outcome against. It never changes the configuration.
    routing_decision_id: Optional[HandleStr] = None
    # Regime boundaries from an authorized source, as row offsets into the dataset. Evidence only.
    known_boundary_positions: Optional[list[StrictInt]] = None

    @model_validator(mode="after")
    def _explicit_exogeneity(self) -> "DiscoveryRequest":
        if self.enforce_setpoint_tiers and not self.acknowledge_setpoint_exogeneity:
            raise ValueError(
                "enforce_setpoint_tiers assumes setpoints have no observed or latent causes; "
                "set acknowledge_setpoint_exogeneity=true to accept that assumption explicitly."
            )
        return self


class Edge(BaseModel):
    source: str
    target: str
    source_endpoint: Literal["TAIL", "ARROW", "CIRCLE"]
    target_endpoint: Literal["TAIL", "ARROW", "CIRCLE"]
    notation: str


class EdgeOrientation(BaseModel):
    """Per-edge provenance of the endpoint marks; aligned with DiscoveryReport.edges."""
    source: str
    target: str
    direction_status: Literal["directed", "partially_directed", "undirected", "bidirected"]
    orientation_source: Literal["observational", "background_knowledge", "unresolved"]
    bk_influenced_ends: list[Literal["source", "target"]] = []


class BoundaryEvidence(BaseModel):
    assessment_available: bool
    crosses_known_boundary: Optional[bool]
    boundary_positions: list[int]
    explanation: str


class DiscoveryReport(BaseModel):
    status: Literal["SUCCESS", "INSUFFICIENT_DATA"]
    algorithm: str
    ci_test: str
    alpha: float
    n_rows_input: int
    n_rows_used: int
    variables: list[str]
    edges: list[Edge]
    sampling_strategy: str
    subsampled: bool
    regime_label: Optional[str]
    enforce_setpoint_tiers: bool
    assumptions: list[str]
    limitations: list[str]
    reason: Optional[str]
    min_detectable_effect: Optional[float] = None  # set only for ci_test=fisherz_power
    effective_sample_size: Optional[bool] = None  # set only for ci_test=fisherz_power
    boundary_evidence: Optional[BoundaryEvidence] = None
    edge_orientations: list[EdgeOrientation] = []
    observational_edges: Optional[list[Edge]] = None  # the same search without background knowledge, when it was on


class DiscoveryResult(BaseModel):
    dataset_id: str
    report_id: str
    config: dict[str, Any]  # the full DiscoveryConfig used, every field
    setpoint_exogeneity_assumed: bool
    report: DiscoveryReport
    created_at: str


# ------------------------------------------------------------------ SCM / identification / estimation
class ModelRequest(_Strict):
    dataset_id: HandleStr
    report_id: HandleStr


class ModelResult(BaseModel):
    dataset_id: str
    report_id: str
    model_id: str
    scm: dict[str, Any]


class IdentificationRequest(_Strict):
    dataset_id: HandleStr
    report_id: HandleStr
    model_id: HandleStr
    treatment: str
    outcome: str


class Identification(BaseModel):
    treatment: str
    outcome: str
    effect_type: str
    method: str
    status: Literal["IDENTIFIED", "INSUFFICIENT_INFORMATION", "UNSUPPORTED"]
    adjustment_set: Optional[list[str]]
    assumptions: list[str]
    reasoning: list[str]
    model_id: str
    schema_version: str
    latent_confounding_represented: bool
    rigour: str
    implied_null_effect: bool


class IdentificationResult(BaseModel):
    dataset_id: str
    report_id: str
    model_id: str
    identification_id: str
    identification: Identification
    memory_context: Optional[MemoryContext] = None  # advisory history; never an input to the analysis


class EstimateRequest(_Strict):
    dataset_id: HandleStr
    report_id: HandleStr
    model_id: HandleStr
    identification_id: HandleStr
    target_value: StrictFiniteFloat
    baseline_value: Optional[StrictFiniteFloat] = None
    single_regime_confirmed: StrictBool = False
    temporal_continuity_confirmed: StrictBool = False


class Estimate(BaseModel):
    evidence_class: Optional[EvidenceClass] = None  # Older saved investigations predate this label.
    treatment: str
    outcome: str
    target_value: float
    baseline_value: Optional[float]
    adjustment_set: list[str]
    outcome_type: str
    estimator_name: str
    status: Literal["ESTIMATED", "INSUFFICIENT_DATA", "UNSUPPORTED"]
    estimated_target_mean: Optional[float]
    estimated_baseline_mean: Optional[float]
    estimated_effect: Optional[float]
    ci_lower: Optional[float]
    ci_upper: Optional[float]
    bootstrap_method: str
    bootstrap_success_count: int
    bootstrap_requested_count: int
    bootstrap_success_rate: Optional[float]
    n_rows_used: int
    diagnostics: dict[str, Any]
    assumptions: list[str]
    limitations: list[str]
    reasoning: list[str]
    model_id: str


class EstimateResult(BaseModel):
    estimate_id: str
    dataset_id: str
    report_id: str
    model_id: str
    identification_id: str
    estimate: Estimate
    known_caveats: list[str]  # evaluation-derived limits the estimator cannot see (routing.known_estimate_caveats)
    created_at: str
    memory_context: Optional[MemoryContext] = None  # advisory history; absent in saved investigations


class CounterfactualRequest(_Strict):
    estimate_id: HandleStr
    reference_row: StrictInt
    assumptions_confirmed: StrictBool = False


class CounterfactualFittingData(BaseModel):
    source: Literal["simulator", "csv_upload", "window"]
    row_count: int
    parent_dataset_id: Optional[str]
    window: Optional[dict[str, int]]


class CounterfactualResult(BaseModel):
    model_config = ConfigDict(extra="allow")
    counterfactual_id: str
    created_at: str
    evidence_class: Literal[EvidenceClass.MODEL_BASED_COUNTERFACTUAL, EvidenceClass.UNSUPPORTED_EFFECT]
    abstention_reason: Optional[str]
    model_version: str
    reference_row: int
    treatment: str
    outcome: str
    baseline_value: Optional[FiniteFloat]
    target_value: Optional[FiniteFloat]
    adjustment_set: list[str]
    assumptions: list[str]
    assumptions_confirmed: bool
    identification_assumptions: list[str]
    noise_handling: str
    diagnostics: dict[str, Any]
    dataset_id: str
    dataset_fingerprint: str
    synthetic: bool
    estimate_id: str
    report_id: str
    model_id: str
    identification_id: str
    fitting_data: Optional[CounterfactualFittingData] = None  # Added in v2. Older records retain their artifact IDs.
    estimand: Literal["observed_row_counterfactual_outcome"] = "observed_row_counterfactual_outcome"
    limitations: Optional[list[str]] = None
    uncertainty_interpretation: Optional[str] = None
    reference_outcome: Optional[FiniteFloat] = None
    reference_residual: Optional[FiniteFloat] = None
    predicted_outcome: Optional[FiniteFloat] = None
    outcome_interval: Optional[tuple[FiniteFloat, FiniteFloat]] = None
    functional_form: Optional[Literal["additive_linear", "additive_hinges", "additive_quadratic"]] = None
    treatment_knots: Optional[list[FiniteFloat]] = None
    interval_method: Optional[str] = None

    @model_validator(mode="after")
    def _check_evidence(self) -> "CounterfactualResult":
        if self.evidence_class == EvidenceClass.MODEL_BASED_COUNTERFACTUAL:
            if (self.abstention_reason or self.reference_outcome is None or self.predicted_outcome is None
                    or self.outcome_interval is None or self.outcome_interval[0] > self.outcome_interval[1]):
                raise ValueError("A fitted scenario requires its observed outcome, prediction and ordered finite interval.")
        elif not self.abstention_reason or self.predicted_outcome is not None or self.outcome_interval is not None:
            raise ValueError("An abstention requires a reason and cannot report an outcome or interval.")
        return self


# ------------------------------------------------------------------ investigations
class InvestigationRequest(_Strict):
    title: str = Field(min_length=1, max_length=120)
    dataset_id: HandleStr
    report_id: HandleStr
    model_id: HandleStr
    identification_id: HandleStr
    estimate_id: Optional[HandleStr] = None
    notes: Optional[str] = Field(default=None, max_length=2000)


class InvestigationSummary(BaseModel):
    investigation_id: str
    title: str
    created_at: str
    dataset_id: str
    report_id: str
    model_id: str
    identification_id: str
    estimate_id: Optional[str]
    treatment: str
    outcome: str
    identification_status: str
    estimate_status: Optional[str]
    dataset_label: Optional[str] = None
    parent_dataset_label: Optional[str] = None
    process_context: Optional[str] = None
    dataset_spec_id: Optional[str] = None
    evidence_class: Optional[EvidenceClass] = None
    ci_test: str
    setpoint_exogeneity_assumed: bool
    # "ok": the file matches the digest written at save time; "mismatch": edited after saving;
    # "unverified": saved before Phase 3.5, when no digest was recorded.
    integrity: Literal["ok", "mismatch", "unverified"] = "unverified"


class Investigation(InvestigationSummary):
    record_version: Optional[int] = None
    integrity_sha256: Optional[str] = None
    execution_run_id: Optional[str] = None
    notes: Optional[str]
    dataset: DatasetSummary
    discovery: DiscoveryResult
    scm: dict[str, Any]
    identification: Identification
    estimate: Optional[EstimateResult]
    data_quality: Optional[dict[str, Any]]
    regime: Optional[dict[str, Any]]


class DatasetStats(BaseModel):
    count: int
    missing: int
    mean: Optional[float]
    std: Optional[float]
    min: Optional[float]
    max: Optional[float]


class DatasetDescription(DatasetSummary):
    summary: dict[str, DatasetStats]  # per numeric column; no raw rows
    latest_quality_status: Optional[str]


class CompareRequest(_Strict):
    investigation_a: HandleStr
    investigation_b: HandleStr


class Health(BaseModel):
    status: Literal["ok"]
    service: str
    version: str
    datasets: int
    investigations: int
    investigation_runs: int


# ------------------------------------------------------------------ causal memory (Phase 4)
class MemorySearchResult(BaseModel):
    claims: list[ClaimView]
    sync: dict[str, Any]
    compared_with_dataset: Optional[str]


class ClaimReviewRequest(_Strict):
    status: Literal["superseded", "invalidated"]
    reason: str = Field(min_length=1, max_length=2000)


# ------------------------------------------------------------------ unified investigation
class DiagnosticWindow(_Strict):
    start: StrictInt
    end: StrictInt
    label: Optional[str] = Field(default=None, max_length=64)


class InvestigateRequest(_Strict):
    dataset_id: HandleStr
    treatment: HandleStr
    outcome: HandleStr
    # Without an accepted decision the run stops after routing with status needs_acceptance.
    routing_decision_id: Optional[HandleStr] = None
    setpoints_exogenous_confirmed: StrictBool = False  # passed to routing only; never enables discovery tiers
    target_value: Optional[StrictFiniteFloat] = None
    baseline_value: Optional[StrictFiniteFloat] = None
    single_regime_confirmed: StrictBool = False
    temporal_continuity_confirmed: StrictBool = False
    diagnostic_controls: Optional[list[HandleStr]] = Field(default=None, max_length=8)
    diagnostic_windows: Optional[list[DiagnosticWindow]] = Field(default=None, min_length=2, max_length=6)
    title: Optional[str] = Field(default=None, min_length=1, max_length=120)
    engineer_graph_id: Optional[str] = Field(default=None, min_length=1, max_length=64)


class ExperimentRequest(_Strict):
    mode: Literal["exact", "reexecute", "compare"]
    run_id: HandleStr
    other_run_id: Optional[HandleStr] = None


class InvestigationStage(BaseModel):
    model_config = ConfigDict(extra="allow")
    stage: str
    status: Literal["ok", "warning", "needs_input", "abstained", "failed", "skipped"]
    summary: str


class InvestigationRun(BaseModel):
    run_id: Optional[str]
    created_at: str
    title: Optional[str]
    workflow: str
    status: Literal["completed", "abstained", "needs_acceptance", "failed"]
    headline: str
    dataset_id: str
    treatment: str
    outcome: str
    stages: list[InvestigationStage]
    abstentions: list[dict[str, str]]
    failures: list[dict[str, str]]
    assumptions: list[str]
    limitations: list[str]
    contradictions: list[dict[str, Any]]
    setpoint_exogeneity_assumed: bool
    user_confirmations: dict[str, Any]
    dataset: dict[str, Any]
    quality: Optional[dict[str, Any]]
    regime: Optional[dict[str, Any]]
    routing: Optional[dict[str, Any]]
    discovery: Optional[dict[str, Any]]
    graph_uncertainty: Optional[dict[str, Any]]
    model_id: Optional[str]
    identification: Optional[dict[str, Any]]
    estimate: Optional[dict[str, Any]]
    diagnostics: Optional[dict[str, Any]]
    simulation: Optional[dict[str, Any]] = None
    memory_context: Optional[dict[str, Any]]
    investigation_id: Optional[str]
    persistence: dict[str, Any]
    execution: Optional[dict[str, Any]] = None
    record_version: Optional[int] = None
    integrity_sha256: Optional[str] = None
    integrity: Optional[str] = None


class InvestigationRunSummary(BaseModel):
    run_id: str
    created_at: str
    title: Optional[str]
    dataset_id: str
    treatment: str
    outcome: str
    status: str
    headline: str
    investigation_id: Optional[str]
    integrity: Optional[str]


# ------------------------------------------------------------------ engineer-declared DAGs & conditional predictions
class EngineerEdgeRequest(_Strict):
    source: str = Field(min_length=1, max_length=64)
    target: str = Field(min_length=1, max_length=64)


class EngineerGraphRequest(_Strict):
    graph_id: Optional[str] = Field(default=None, min_length=1, max_length=64)
    version: str = Field(default="1.0.0", min_length=1, max_length=32)
    variables: list[str] = Field(min_length=1, max_length=200)
    edges: list[EngineerEdgeRequest] = Field(default_factory=list, max_length=500)
    author: str = Field(min_length=1, max_length=120)
    source_reference: str = Field(min_length=1, max_length=200)
    assumptions: list[str] = Field(min_length=1, max_length=50)


class ConditionalPredictionRequest(_Strict):
    treatment: HandleStr
    outcome: HandleStr
    baseline_value: FiniteFloat
    target_value: FiniteFloat
    single_regime_confirmed: StrictBool = False
    temporal_continuity_confirmed: StrictBool = False
    seed: StrictInt = Field(default=42, ge=0)


# ------------------------------------------------------------------ Gemini investigation copilot
class CopilotChatTurn(_Strict):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class CopilotChatRequest(_Strict):
    question: str = Field(min_length=1, max_length=2000)
    dataset_id: Optional[HandleStr] = None
    run_id: Optional[HandleStr] = None
    investigation_id: Optional[HandleStr] = None
    compare_investigation_id: Optional[HandleStr] = None
    history: list[CopilotChatTurn] = Field(default_factory=list, max_length=20)
