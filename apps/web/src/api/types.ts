// Mirror of apps/api/twinie_api/schemas.py. Keep the two in step.

export type Endpoint = "TAIL" | "ARROW" | "CIRCLE";

export interface DatasetSummary {
  dataset_id: string;
  source: "simulator" | "csv_upload" | "window";
  label: string | null;
  parent_dataset_id: string | null;
  window: { start: number; end: number } | null;
  row_count: number;
  columns: string[];
  dtypes: Record<string, string>;
  missing: Record<string, number>;
  dataset_fingerprint: string;
  synthetic: boolean;
  created_at: string;
  schema_kind?: string; // "generic" only for the explicit generic upload
  scenario?: ScenarioInfo | null; // guided factory scenario metadata (never ground truth)
}

export interface ScenarioInfo {
  scenario_id: string; title: string; description: string; data_notice: string;
  windows: { baseline: { start: number; end: number; label: string }; incident: { start: number; end: number; label: string } };
  suggested_question: { text: string; outcome: string; treatment: string };
  preview_variables: string[]; origin: "canonical" | "generated"; seed: number;
}

export interface ScenarioCard extends Omit<ScenarioInfo, "origin"> {
  n_observations: number; n_variables: number; columns: string[]; approx_load_seconds: number; csv_sha256: string;
  series: Record<string, number[]>; series_stride: number;
}

export interface Hypothesis {
  id: string; title: string; explanation: string;
  status: "supported" | "contradicted" | "inconclusive" | "requires_further_investigation";
  supporting_evidence: string[]; contradicting_evidence: string[]; missing_evidence: string[];
  variables: string[]; related_edges: string[]; suggested_next_investigation: string; confidence: null;
}
export interface HypothesisSet { outcome: string; hypotheses: Hypothesis[]; effect_context: string | null; method: string; notes: string[] }

export interface SimulationResult {
  simulation_id: string; control_variable: string; baseline_control_value: number; intervention_value: number;
  baseline_metrics: Record<string, number>; intervention_metrics: Record<string, number>;
  metric_deltas: Record<string, { absolute_change: number; relative_change: number | null }>;
  seed: number; n_observations: number; limitations: string[]; simulation_only: boolean;
}

export interface DatasetPreview {
  dataset_id: string;
  offset: number;
  rows: Record<string, number | null>[];
  series: Record<string, (number | null)[]>;
  series_stride: number;
}

export interface QualityIssue {
  code: string;
  severity: "WARNING" | "FAIL";
  message: string;
  affected_columns: string[];
  count: number;
  example_indices: unknown[];
}

export interface QualityReport {
  dataset_id: string;
  status: "PASS" | "WARNING" | "FAIL";
  n_rows: number;
  n_issues: number;
  issues: QualityIssue[];
}

export interface RegimeResult {
  dataset_id: string;
  reference_window: { start: number; end: number; row_count: number };
  current_window: { start: number; end: number; row_count: number };
  report: {
    status: "STABLE" | "CHANGE_DETECTED" | "INSUFFICIENT_DATA";
    n_reference_rows: number;
    n_current_rows: number;
    monitored_columns: string[];
    skipped_columns: string[];
    distribution_changes: { variable: string; shift_types: string[]; severity: "LOW" | "MEDIUM" | "HIGH"; effect_size: number | null }[];
    relationship_changes: {
      variables: [string, string]; severity: "LOW" | "MEDIUM" | "HIGH"; reference_correlation: number;
      current_correlation: number; correlation_difference: number; direction_reversed: boolean;
    }[];
    affected_variables: string[];
    [k: string]: unknown;
  };
}

export interface DiscoveryConfig {
  algorithm: "fci" | "pc";
  ci_test: "kci" | "fisherz" | "fisherz_power";
  alpha: number;
  max_samples: number;
  seed: number;
  enforce_setpoint_tiers: boolean;
  min_failure_events: number;
  subsampling_strategy: string;
  min_detectable_effect: number;
  effective_sample_size: boolean;
}

export interface RoutingCandidate {
  key: string;
  label: string;
  config: DiscoveryConfig;
  eligible: boolean;
  reasons: string[];
  assumptions: string[];
  evidence: Record<string, unknown> | null;
  evidence_applies: boolean;
  rank: number | null;
  rank_key: number[] | null;
}

export interface RouteDecision {
  decision_id: string;
  created_at: string;
  dataset_id: string;
  router: string;
  adaptive: boolean;
  status: "recommended" | "needs_input" | "abstained";
  selected: DiscoveryConfig | null;
  selected_candidate: string | null;
  sufficiently_supported: boolean;
  support_reasons: string[];
  rationale: string[];
  candidates: RoutingCandidate[];
  rejected: { config: string; reason: string }[];
  assumptions: string[];
  assumptions_to_confirm: string[];
  missing_inputs: string[];
  limitations: string[];
  warnings: string[];
  estimation_pathway: string | null;
  evidence: string;
  score_note: string;
  fixed_router_selected: DiscoveryConfig | null;
  inputs: Record<string, unknown>;
  memory: { note?: string; error: string | null; claims: { claim_id: string; treatment: string; outcome: string; status: string;
    evidence: number; configurations_used: string[]; different_regime_evidence: number }[]; contradictions: Contradiction[] };
  acceptances: Record<string, unknown>[];
  outcomes: { report_id: string; followed: boolean; discovery_status: string; edges: number; created_at: string }[];
  accepted: boolean;
}

export interface DiscoveryRequest {
  dataset_id: string;
  algorithm: DiscoveryConfig["algorithm"];
  ci_test: DiscoveryConfig["ci_test"];
  alpha: number;
  max_samples: number;
  seed: number;
  min_detectable_effect: number;
  effective_sample_size: boolean;
  enforce_setpoint_tiers: boolean;
  acknowledge_setpoint_exogeneity: boolean;
  routing_decision_id?: string | null;
}

export interface Edge {
  source: string;
  target: string;
  source_endpoint: Endpoint;
  target_endpoint: Endpoint;
  notation: string;
}

export type DirectionStatus = "directed" | "partially_directed" | "undirected" | "bidirected";
export type OrientationSource = "observational" | "background_knowledge" | "unresolved";

/** How one edge's marks were obtained; aligned with DiscoveryReport.edges. */
export interface EdgeOrientation {
  source: string;
  target: string;
  direction_status: DirectionStatus;
  orientation_source: OrientationSource;
  bk_influenced_ends: ("source" | "target")[];
}

export interface BoundaryEvidence {
  assessment_available: boolean;
  crosses_known_boundary: boolean | null;
  boundary_positions: number[];
  explanation: string;
}

export interface DiscoveryReport {
  status: "SUCCESS" | "INSUFFICIENT_DATA";
  algorithm: string;
  ci_test: string;
  alpha: number;
  n_rows_input: number;
  n_rows_used: number;
  variables: string[];
  edges: Edge[];
  sampling_strategy: string;
  subsampled: boolean;
  regime_label: string | null;
  enforce_setpoint_tiers: boolean;
  assumptions: string[];
  limitations: string[];
  reason: string | null;
  min_detectable_effect?: number | null; // set only for ci_test=fisherz_power
  effective_sample_size?: boolean | null; // set only for ci_test=fisherz_power
  boundary_evidence?: BoundaryEvidence | null; // only meaningful when the caller supplied known boundaries
  exogenous_variables?: string[]; // generic datasets only; the factory setpoints are fixed
  edge_orientations?: EdgeOrientation[]; // absent on reports saved before provenance existed
  observational_edges?: Edge[] | null; // the same search without background knowledge; null when none was applied
}

export interface DiscoveryResult {
  dataset_id: string;
  report_id: string;
  config: DiscoveryConfig;
  setpoint_exogeneity_assumed: boolean;
  report: DiscoveryReport;
  created_at: string;
}

export interface ModelResult {
  dataset_id: string;
  report_id: string;
  model_id: string;
  scm: Record<string, unknown>;
}

export interface Identification {
  treatment: string;
  outcome: string;
  effect_type: string;
  method: string;
  status: "IDENTIFIED" | "INSUFFICIENT_INFORMATION" | "UNSUPPORTED";
  adjustment_set: string[] | null;
  assumptions: string[];
  reasoning: string[];
  model_id: string;
  schema_version: string;
  latent_confounding_represented: boolean;
  rigour: string;
  implied_null_effect: boolean;
}

export interface IdentificationResult {
  dataset_id: string;
  report_id: string;
  model_id: string;
  identification_id: string;
  identification: Identification;
  memory_context?: MemoryContext | null;
}

export interface EstimateRequest {
  dataset_id: string;
  report_id: string;
  model_id: string;
  identification_id: string;
  target_value: number;
  baseline_value: number | null;
  single_regime_confirmed: boolean;
  temporal_continuity_confirmed: boolean;
}

export type EvidenceClass = "OBSERVATIONALLY_IDENTIFIED" | "MODEL_BASED_COUNTERFACTUAL" | "SIMULATOR_ONLY" | "UNSUPPORTED_EFFECT";

export interface Counterfactual {
  counterfactual_id: string;
  evidence_class: "MODEL_BASED_COUNTERFACTUAL" | "UNSUPPORTED_EFFECT";
  abstention_reason: string | null;
  reference_row: number;
  treatment: string;
  outcome: string;
  baseline_value: number | null;
  target_value: number | null;
  adjustment_set: string[];
  reference_outcome?: number;
  predicted_outcome?: number;
  outcome_interval?: [number, number];
  functional_form?: string;
  assumptions: string[];
  assumptions_confirmed: boolean;
  noise_handling: string;
  limitations?: string[];
  uncertainty_interpretation?: string;
  model_version: string;
  dataset_id: string;
  dataset_fingerprint: string;
  estimate_id: string;
  report_id: string;
  model_id: string;
  identification_id: string;
  identification_assumptions: string[];
  fitting_data?: { source: DatasetSummary["source"]; row_count: number; parent_dataset_id: string | null; window: { start: number; end: number } | null };
  diagnostics: Record<string, unknown>;
  synthetic: boolean;
}

export interface Estimate {
  evidence_class?: EvidenceClass | null;
  treatment: string;
  outcome: string;
  target_value: number;
  baseline_value: number | null;
  adjustment_set: string[];
  outcome_type: string;
  estimator_name: string;
  status: "ESTIMATED" | "INSUFFICIENT_DATA" | "UNSUPPORTED";
  estimated_target_mean: number | null;
  estimated_baseline_mean: number | null;
  estimated_effect: number | null;
  ci_lower: number | null;
  ci_upper: number | null;
  bootstrap_method: string;
  bootstrap_success_count: number;
  bootstrap_requested_count: number;
  bootstrap_success_rate: number | null;
  n_rows_used: number;
  diagnostics: Record<string, unknown>;
  assumptions: string[];
  limitations: string[];
  reasoning: string[];
  model_id: string;
}

export interface EstimateResult {
  estimate_id: string;
  dataset_id: string;
  report_id: string;
  model_id: string;
  identification_id: string;
  estimate: Estimate;
  known_caveats: string[];
  created_at: string;
  memory_context?: MemoryContext | null;
}

export interface InvestigationSummary {
  dataset_label?: string | null;
  parent_dataset_label?: string | null;
  process_context?: string | null;
  dataset_spec_id?: string | null;
  evidence_class?: EvidenceClass | null;
  investigation_id: string;
  title: string;
  created_at: string;
  dataset_id: string;
  report_id: string;
  model_id: string;
  identification_id: string;
  estimate_id: string | null;
  treatment: string;
  outcome: string;
  identification_status: string;
  estimate_status: string | null;
  ci_test: string;
  setpoint_exogeneity_assumed: boolean;
  /** "ok": file matches the digest written at save time; "mismatch": edited after saving; "unverified": pre-Phase-3.5 record. */
  integrity: "ok" | "mismatch" | "unverified";
}

export interface Investigation extends InvestigationSummary {
  record_version?: number | null;
  integrity_sha256?: string | null;
  execution_run_id?: string | null;
  notes: string | null;
  dataset: DatasetSummary;
  discovery: DiscoveryResult;
  scm: Record<string, unknown>;
  identification: Identification;
  estimate: EstimateResult | null;
  data_quality: QualityReport | null;
  regime: RegimeResult | null;
}

export interface Health {
  status: "ok";
  service: string;
  version: string;
  datasets: number;
  investigations: number;
}

// ------------------------------------------------------------------ causal memory (Phase 4; mirrors twinie/memory/models.py)
export type ClaimStatus = "proposed" | "supported" | "contested" | "superseded" | "invalidated" | "unidentified";

export interface RegimeComparison { verdict: "compatible" | "different" | "unknown"; reasons: string[] }

export interface MemoryEvidence {
  evidence_id: string;
  claim_id: string;
  created_at: string;
  investigation_id: string;
  investigation_integrity: "ok" | "mismatch" | "unverified";
  treatment: string;
  outcome: string;
  identification_status: string;
  adjustment_set: string[] | null;
  estimate_status: string | null;
  estimated_effect: number | null;
  ci_lower: number | null;
  ci_upper: number | null;
  target_value: number | null;
  baseline_value: number | null;
  assumptions: string[];
  ci_test: string | null;
  setpoint_exogeneity_assumed: boolean | null;
  model_id: string;
  dataset_id: string;
  regime: { regime_label: string | null; synthetic: boolean | null; regime_assessment_status: string | null };
  integrity?: "ok" | "mismatch" | "unverified" | null;
}

export interface Contradiction {
  claim_id: string;
  evidence_a: string;
  evidence_b: string;
  directions: string[];
  kind: "genuine_disagreement" | "regime_difference" | "assumption_difference" | "missing_information";
  explanation: string;
  regime: RegimeComparison;
}

export interface StatusChange { at: string; from_status: ClaimStatus | null; to_status: ClaimStatus; reason: string; trigger: string }

export interface ClaimView {
  claim_id: string;
  treatment: string;
  outcome: string;
  status: ClaimStatus;
  status_reason: string;
  directions: string[];
  evidence_ids: string[];
  excluded_evidence_ids: string[];
  history: StatusChange[];
  contradictions: Contradiction[];
  warnings: string[];
  evidence: MemoryEvidence[];
  regime_vs_current: Record<string, RegimeComparison>;
}

export interface MemoryContext {
  advisory: true;
  note: string;
  claims: ClaimView[];
  contradictions_with_current: Contradiction[];
  warnings: string[];
  error: string | null;
}

export interface MemorySearchResult { claims: ClaimView[]; sync: Record<string, unknown>; compared_with_dataset: string | null }

// ------------------------------------------------------------------ unified investigation
export type StageStatus = "ok" | "warning" | "needs_input" | "abstained" | "failed" | "skipped";
export type RunStatus = "completed" | "abstained" | "needs_acceptance" | "failed";

export interface InvestigationStage { stage: string; status: StageStatus; summary: string; [k: string]: unknown }

export interface SlopeWindow {
  label: string; status: "OK" | "INSUFFICIENT_DATA" | "UNSTABLE"; n_rows: number; beta: number | null;
  ci: [number, number] | null; bootstrap_sd: number | null; block_length: number | null; r_squared: number | null;
  residual_variation: number | null; curvature_r2_gain: number | null; treatment_range: [number, number] | null;
  reasons: string[];
}

export interface SlopeComparison {
  reference: string; window: string; difference: number | null; ci: [number, number] | null;
  verdict: "slope_differs" | "no_detectable_difference" | "inconclusive"; warnings: string[];
  treatment_range_overlap: number | null; control_mean_shift_sd: Record<string, number>;
}

export interface ConditionalSlope {
  diagnostic: string; model: string; status: string; windows: SlopeWindow[]; comparisons: SlopeComparison[];
  interpretation: string; assumptions: string[]; source_dataset_id: string; windows_from: string; controls_from: string;
  config: { treatment: string; outcome: string; controls: string[] } & Record<string, unknown>;
}

export interface GraphUncertainty {
  edges: number; by_notation: Record<string, number>; definite_directed: number; bidirected: number;
  with_unresolved_endpoints: number; note: string;
}

export interface InvestigationRun {
  execution?: ExecutionRecord | null;
  run_id: string | null; created_at: string; title: string | null; workflow: string; status: RunStatus; headline: string;
  dataset_id: string; treatment: string; outcome: string; stages: InvestigationStage[];
  abstentions: { stage: string; reason: string }[]; failures: { stage: string; reason: string }[];
  assumptions: string[]; limitations: string[]; contradictions: Contradiction[]; setpoint_exogeneity_assumed: boolean;
  user_confirmations: { routing_decision_id: string | null; routing_accepted: boolean };
  dataset: DatasetSummary; quality: QualityReport | null;
  regime: { fit: { verdict: string; reason: string }; check: RegimeResult | null } | null;
  routing: RouteDecision | null; discovery: DiscoveryResult | null; graph_uncertainty: GraphUncertainty | null;
  model_id: string | null; identification: IdentificationResult | null;
  estimate: (EstimateResult & { contrast: string }) | null;
  diagnostics: { conditional_slope: ConditionalSlope } | null;
  simulation?: Record<string, unknown> | null;
  memory_context: MemoryContext | null;
  investigation_id: string | null; persistence: { investigation_id: string | null; run_id: string | null; errors: string[] };
  integrity?: string | null;
}

export interface InvestigationRunSummary {
  run_id: string; created_at: string; title: string | null; dataset_id: string; treatment: string; outcome: string;
  status: RunStatus; headline: string; investigation_id: string | null; integrity: string | null;
}

export interface InvestigateRequest {
  dataset_id: string; treatment: string; outcome: string; routing_decision_id?: string | null;
  setpoints_exogenous_confirmed?: boolean; target_value?: number | null; baseline_value?: number | null;
  single_regime_confirmed?: boolean; temporal_continuity_confirmed?: boolean; title?: string | null;
  engineer_graph_id?: string | null;
}

// ---- engineer-declared DAGs & conditional predictions ----
export interface EngineerDeclaredGraph {
  graph_id: string; version: string; origin: "ENGINEER_DECLARED"; dataset_id: string;
  variables: string[]; edges: { source: string; target: string }[];
  dataset_fingerprint: string; spec_id: string; spec_version: number;
  author: string; source_reference: string; declared_at: string; assumptions: string[];
  graph_fingerprint: string; integrity?: string;
}
export interface ConditionalPredictionReport {
  prediction_id: string; created_at: string; dataset_id: string; graph_id: string;
  status: "CONDITIONALLY_PREDICTED" | "ABSTAINED" | "UNSUPPORTED";
  treatment: string; outcome: string; baseline_value: number | null; target_value: number | null;
  paired_difference: number | null; evidence_classification: string;
  actual_intervention_executed: boolean;
  baseline_outcome: { mean: number; std: number; n_simulations: number } | null;
  target_outcome: { mean: number; std: number; n_simulations: number } | null;
  reasons: { code: string; message: string; variable?: string | null }[];
  engineer_assumptions: string[]; model_assumptions: string[]; limitations: string[];
}

// ---- Gemini investigation copilot ----
export interface CopilotStatus {
  configured: boolean; model: string; sdk_available: boolean; message: string;
}
export interface CopilotChatTurn { role: "user" | "assistant"; content: string }
export interface CopilotChatResponse {
  answer: string; model: string; context_summary: Record<string, unknown>;
}

// ---- execution records (execution_v1) ----
export type ExecStatus = "PENDING" | "QUEUED" | "RUNNING" | "COMPLETED" | "ABSTAINED" | "AWAITING_INPUT" | "FAILED" | "SKIPPED";
export interface ExecStage {
  stage_id: string; stage_name: string; status: ExecStatus; started_at: string | null; finished_at: string | null;
  duration_ms: number | null; dependencies: string[]; summary: string | null; input_reference: unknown; output_reference: unknown;
  configuration: unknown; evidence: unknown[]; assumptions: string[]; warnings: string[]; error: string | null; skip_reason: string | null;
}
export interface ExecEvent {
  event_id: string; run_id: string; stage_id: string | null; type: string; timestamp: string; sequence: number; payload: Record<string, unknown>;
}
export interface ExecutionRecord {
  run_id: string; execution_version: string; workflow_version: string; dataset_id: string; dataset_fingerprint: string | null;
  treatment: string; outcome: string; configuration_fingerprint: string | null; canonical_configuration: Record<string, unknown> | null;
  started_at: string; finished_at: string | null; duration_ms: number | null; overall_status: ExecStatus | "RUNNING";
  headline: string | null; graph: { nodes: string[]; edges: [string, string][] }; warnings: { stage: string; message: string }[];
  failures: { stage: string; reason: string }[]; abstentions: { stage: string; reason: string }[];
  stages: ExecStage[]; events: ExecEvent[]; interrupted?: boolean;
}
export interface ExecutionSummary {
  run_id: string; dataset_id: string; treatment: string; outcome: string; started_at: string; finished_at: string | null;
  duration_ms: number | null; overall_status: string; headline: string | null; configuration_fingerprint: string | null; dataset_fingerprint: string | null;
}
export interface Experiment { experiment_id: string; created_at: string; mode: string; run_id: string; other_run_id: string | null }
export interface DurationStats { n: number; min?: number; max?: number; mean?: number; p50?: number; p95?: number; percentiles_withheld?: string }
export interface OperationalMetrics {
  runs: number; by_status: Record<string, number>; run_duration_ms: DurationStats; stage_duration_ms: Record<string, DurationStats>;
  stage_status: Record<string, Record<string, number>>; discovery_cache_hits: number; min_samples_for_percentiles: number; note: string;
}

// ---- dataset context: specification, events, snapshots, recommendations
export interface Capability { status: "SUPPORTED" | "UNSUPPORTED" | "REQUIRES_EVIDENCE"; reasons: string[] }
export interface Capabilities {
  dataset_id: string; spec_id: string | null; spec_version: number | null; dataset_fingerprint: string;
  capabilities: Record<string, Capability>; advisory: string[];
}
export interface EventSetSummary { event_set_id: string; created_at: string; source: string; timezone: string; event_count: number; rejected_count: number; duplicate_count: number }
export interface EventAlignment {
  event_set_id: string; rejected_count: number; duplicate_count: number; interpretation: string;
  placed: { source_index: number; kind: string; variable: string | null; row: number; row_range: [number, number]; ambiguous_row: boolean }[];
  outside_dataset: unknown[]; rows_with_multiple_events: number[]; ambiguous_count: number;
}
export interface SnapshotSummary { snapshot_id: string; created_at: string; label: string | null; report_id: string; status: string; edge_count: number; spec_version: number | null; algorithm: string; ci_test: string; regime: { label: string | null; window: { start: number; end: number } | null } }
export interface SnapshotChange { variables: string[]; change: string; baseline: string | null; other: string | null; uncertain: boolean; possible_explanations: string[]; resolution?: string }
export interface SnapshotComparison {
  status: string; interpretation: string; notes?: string[]; reasons?: string[]; counts: Record<string, number>;
  config_differences?: Record<string, unknown[]>; changes: SnapshotChange[]; unresolved_edges?: number;
}
export interface RecommendationRow {
  candidate: number; step: number; cost: number; rejected_because: string[]; meets_goal?: string;
  evidence?: { effect?: number; ci_lower?: number; ci_upper?: number; outcome_change?: number; simulation_only?: boolean };
}
export interface Recommendation {
  evidence_class?: EvidenceClass;
  recommendation_id: string; tier: "IDENTIFIED" | "SIMULATOR_ONLY" | "UNSUPPORTED";
  status: "RECOMMENDED" | "SIMULATION_FINDING" | "NO_FEASIBLE_CANDIDATE" | "NOT_SUPPORTED";
  treatment: string; outcome: string; baseline_value: number; candidates: RecommendationRow[]; selected: RecommendationRow | null;
  reasons: string[]; approval: { policy: string }; visible_limits: { tier_meaning: string; reversible_as_stated_by_requester: boolean | null };
  approvals?: { decision: string; decided_by: string; created_at: string }[];
}
