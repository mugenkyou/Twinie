import type {
  Counterfactual, DatasetPreview, ScenarioCard, HypothesisSet, SimulationResult, DatasetSummary, DiscoveryRequest, DiscoveryResult, EstimateRequest, EstimateResult, Health,
  IdentificationResult, Investigation, InvestigationSummary, ModelResult, QualityReport, RegimeResult, RouteDecision,
  Capabilities, EventAlignment, EventSetSummary, Recommendation, SnapshotComparison, SnapshotSummary,
  Contradiction, MemorySearchResult, InvestigateRequest, ExecutionRecord, ExecutionSummary, Experiment, OperationalMetrics, InvestigationRun, InvestigationRunSummary,
  EngineerDeclaredGraph, ConditionalPredictionReport, CopilotStatus, CopilotChatTurn, CopilotChatResponse,
} from "./types";

/** An API error carrying the backend's own message (FastAPI `detail`). */
export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

function detailText(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((d) => {
      if (!d || typeof d !== "object" || !("msg" in d)) return String(d);
      const loc = "loc" in d && Array.isArray(d.loc) ? d.loc.filter((p: unknown) => p !== "body").join(".") : "";
      return loc ? `${loc}: ${String(d.msg)}` : String(d.msg);
    }).join("; ");
  }
  return JSON.stringify(detail);
}

export function resolveApiBase(configured?: string): string {
  const trimmed = (configured ?? "").trim().replace(/\/+$/, "");
  if (!trimmed) return "/api";
  return trimmed.endsWith("/api") ? trimmed : `${trimmed}/api`;
}

export const API_BASE = resolveApiBase(import.meta.env.VITE_API_BASE_URL);

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, init);
  } catch {
    throw new ApiError(0, "Cannot reach the Twinie API. Is it running?");
  }
  const body = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, typeof body === "object" && body !== null && "detail" in body ? detailText(body.detail) : `HTTP ${res.status}`);
  return body as T;
}

const post = <T>(path: string, body: unknown) =>
  call<T>(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export const api = {
  health: () => call<Health>("/health"),
  capabilities: (id: string) => call<Capabilities>(`/datasets/${id}/capabilities`),
  attachSpecification: (id: string, spec: unknown) => post<unknown>(`/datasets/${id}/specification`, spec),
  eventSets: (id: string) => call<EventSetSummary[]>(`/datasets/${id}/events`),
  ingestEvents: (id: string, source: string, events: unknown[]) => post<EventSetSummary>(`/datasets/${id}/events`, { source, events }),
  alignEvents: (id: string, eventSet: string) => post<EventAlignment>(`/datasets/${id}/events/${eventSet}/align`, {}),
  snapshots: (id: string) => call<SnapshotSummary[]>(`/datasets/${id}/snapshots`),
  createSnapshot: (id: string, report_id: string, label?: string) => post<SnapshotSummary>(`/datasets/${id}/snapshots`, { report_id, label: label || undefined }),
  compareSnapshots: (baseline_id: string, other_id: string) => post<SnapshotComparison>("/snapshots/compare", { baseline_id, other_id }),
  recommend: (id: string, body: unknown) => post<Recommendation>(`/datasets/${id}/recommendations`, body),
  decideRecommendation: (rid: string, decision: "approve" | "reject", decided_by: string) =>
    post<unknown>(`/recommendations/${rid}/decision`, { decision, decided_by }),
  getRecommendation: (rid: string) => call<Recommendation>(`/recommendations/${rid}`),
  datasets: () => call<DatasetSummary[]>("/datasets"),
  loadSimulator: (seed: number | null, sample_count: number | null) =>
    post<DatasetSummary>("/datasets/simulator", { seed, sample_count }),
  scenarioCard: () => call<ScenarioCard>("/scenarios/factory-cooling-failure"),
  loadScenario: (seed: number | null) => post<DatasetSummary>("/scenarios/factory-cooling-failure", { seed }),
  hypotheses: (req: { dataset_id: string; report_id: string; outcome: string; identification_id?: string | null; estimate_id?: string | null }) =>
    post<HypothesisSet>("/hypotheses", req),
  investigationHypotheses: (id: string) => call<HypothesisSet>(`/investigations/${id}/hypotheses`),
  simulate: (dataset_id: string, control_variable: string, intervention_value: number) =>
    post<SimulationResult>(`/datasets/${dataset_id}/simulations`, { control_variable, intervention_value }),
  uploadCsv: (file: File, generic = false) => {
    const form = new FormData();
    form.append("file", file);
    if (generic) form.append("generic", "true");
    return call<DatasetSummary>("/datasets/upload", { method: "POST", body: form });
  },
  createWindow: (id: string, start: number, end: number, label: string | null) =>
    post<DatasetSummary>(`/datasets/${id}/windows`, { start, end, label }),
  preview: (id: string, limit = 25, points?: number) => call<DatasetPreview>(`/datasets/${id}/preview?limit=${limit}${points ? `&points=${points}` : ""}`),
  assessQuality: (id: string) => post<QualityReport>(`/datasets/${id}/quality`, {}),
  assessRegime: (id: string, w: { reference_start: number; reference_end: number; current_start: number; current_end: number }) =>
    post<RegimeResult>(`/datasets/${id}/regime`, w),
  route: (dataset_id: string, setpoints_exogenous_confirmed: boolean) =>
    post<RouteDecision>("/routing/discovery", { dataset_id, setpoints_exogenous_confirmed }),
  routingHistory: (dataset_id: string) => call<RouteDecision[]>(`/routing/decisions?dataset_id=${encodeURIComponent(dataset_id)}&limit=10`),
  acceptRoute: (decision_id: string, acknowledge_setpoint_exogeneity: boolean) =>
    post<RouteDecision>(`/routing/decisions/${decision_id}/accept`, { acknowledge_setpoint_exogeneity }),
  discover: (req: DiscoveryRequest) => post<DiscoveryResult>("/discovery", req),
  reports: () => call<DiscoveryResult[]>("/reports"),
  buildModel: (dataset_id: string, report_id: string) => post<ModelResult>("/models", { dataset_id, report_id }),
  identify: (req: { dataset_id: string; report_id: string; model_id: string; treatment: string; outcome: string }) =>
    post<IdentificationResult>("/identifications", req),
  estimate: (req: EstimateRequest) => post<EstimateResult>("/estimates", req),
  fitCounterfactual: (estimate_id: string, reference_row: number, assumptions_confirmed: boolean) =>
    post<Counterfactual>("/counterfactuals", { estimate_id, reference_row, assumptions_confirmed }),
  saveInvestigation: (req: {
    title: string; dataset_id: string; report_id: string; model_id: string; identification_id: string;
    estimate_id: string | null; notes: string | null;
  }) => post<Investigation>("/investigations", req),
  investigations: (q = "") => call<InvestigationSummary[]>(`/investigations${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  investigation: (id: string) => call<Investigation>(`/investigations/${id}`),
  memoryClaims: (q: { treatment?: string; outcome?: string; status?: string }) => {
    const params = new URLSearchParams(Object.entries(q).filter(([, v]) => v) as [string, string][]);
    const qs = params.toString();
    return call<MemorySearchResult>(`/memory/claims${qs ? `?${qs}` : ""}`);
  },
  memoryContradictions: () => call<Contradiction[]>("/memory/contradictions"),
  investigate: (req: InvestigateRequest) => post<InvestigationRun>("/investigate", req),
  investigationRuns: (dataset_id: string) =>
    call<InvestigationRunSummary[]>(`/investigate/runs?dataset_id=${encodeURIComponent(dataset_id)}&limit=20`),
  startExecution: (req: InvestigateRequest) => post<{ run_id: string; status: string }>("/executions/start", req),
  execution: (run_id: string) => call<ExecutionRecord>(`/executions/${run_id}`),
  executions: () => call<ExecutionSummary[]>("/executions"),
  runExperiment: (req: { mode: "exact" | "reexecute" | "compare"; run_id: string; other_run_id?: string }) =>
    post<Record<string, any>>("/experiments", req),
  experiments: () => call<Experiment[]>("/experiments"),
  experiment: (id: string) => call<{ experiment_id: string; result: Record<string, any> }>(`/experiments/${id}`),
  operationalMetrics: () => call<OperationalMetrics>("/metrics/operations"),
  investigationRun: (run_id: string) => call<InvestigationRun>(`/investigate/runs/${run_id}`),
  engineerGraphs: (dataset_id: string) => call<EngineerDeclaredGraph[]>(`/datasets/${dataset_id}/engineer-graphs`),
  registerEngineerGraph: (dataset_id: string, body: Record<string, unknown>) =>
    post<EngineerDeclaredGraph>(`/datasets/${dataset_id}/engineer-graphs`, body),
  predictConditional: (dataset_id: string, graph_id: string, body: Record<string, unknown>) =>
    post<ConditionalPredictionReport>(`/datasets/${dataset_id}/engineer-graphs/${graph_id}/conditional-predictions`, body),
  conditionalPredictions: (dataset_id: string) =>
    call<ConditionalPredictionReport[]>(`/datasets/${dataset_id}/conditional-predictions`),
  copilotStatus: () => call<CopilotStatus>("/copilot/status"),
  copilotChat: (body: {
    question: string;
    dataset_id?: string | null;
    run_id?: string | null;
    investigation_id?: string | null;
    compare_investigation_id?: string | null;
    history?: CopilotChatTurn[];
  }) => post<CopilotChatResponse>("/copilot/chat", body),
};
