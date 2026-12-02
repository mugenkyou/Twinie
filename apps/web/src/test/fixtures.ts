import type { DatasetSummary, DiscoveryResult, Edge, EstimateResult, Identification } from "../api/types";

export const edge = (source: string, target: string, s: Edge["source_endpoint"], t: Edge["target_endpoint"], notation: string): Edge =>
  ({ source, target, source_endpoint: s, target_endpoint: t, notation });

export const EDGES: Edge[] = [
  edge("coolant_setpoint", "temperature", "TAIL", "ARROW", "coolant_setpoint --> temperature"),
  edge("coolant_flow", "temperature", "CIRCLE", "ARROW", "coolant_flow o-> temperature"),
  edge("machine_load", "pressure", "CIRCLE", "CIRCLE", "machine_load o-o pressure"),
  edge("vibration", "failure", "ARROW", "ARROW", "vibration <-> failure"),
];
export const VARS = ["coolant_setpoint", "coolant_flow", "temperature", "machine_load", "pressure", "vibration", "failure"];

export const DATASET: DatasetSummary = {
  dataset_id: "ds_abc", source: "window", label: "pre_shift", parent_dataset_id: "ds_parent", window: { start: 0, end: 5000 },
  row_count: 5000, columns: ["machine_load_setpoint", "machine_load", "coolant_setpoint", "coolant_flow", "temperature", "vibration", "pressure", "failure"],
  dtypes: {}, missing: {}, dataset_fingerprint: "f".repeat(64), synthetic: true, created_at: "2026-12-02T00:00:00+00:00",
};

export const discovery = (tiers: boolean): DiscoveryResult => ({
  dataset_id: "ds_abc", report_id: "rep_1", setpoint_exogeneity_assumed: tiers, created_at: "",
  config: { algorithm: "fci", ci_test: "fisherz_power", alpha: 0.05, max_samples: 5000, seed: 42, enforce_setpoint_tiers: tiers,
    min_failure_events: 15, subsampling_strategy: "uniform_random", min_detectable_effect: 0.05, effective_sample_size: true },
  report: { status: "SUCCESS", algorithm: "fci", ci_test: "fisherz_power", alpha: 0.05, n_rows_input: 5000, n_rows_used: 5000,
    variables: VARS, edges: EDGES, sampling_strategy: "uniform_random", subsampled: false, regime_label: "pre_shift",
    enforce_setpoint_tiers: tiers, assumptions: ["a"], limitations: ["l"], reason: null },
});

export const IDENT: Identification = {
  treatment: "coolant_setpoint", outcome: "temperature", effect_type: "total", method: "pag_gac_v1", status: "IDENTIFIED",
  adjustment_set: ["machine_load"], assumptions: ["x"], reasoning: ["GAC verified"], model_id: "m1", schema_version: "1",
  latent_confounding_represented: true, rigour: "FORMAL", implied_null_effect: false,
};

export const estimate = (over: Partial<EstimateResult["estimate"]> = {}, caveats: string[] = []): EstimateResult => ({
  estimate_id: "est_1", dataset_id: "ds_abc", report_id: "rep_1", model_id: "m1", identification_id: "id_1", created_at: "",
  known_caveats: caveats,
  estimate: {
    treatment: "coolant_setpoint", outcome: "temperature", target_value: 26.1, baseline_value: 22.5, adjustment_set: ["machine_load"],
    outcome_type: "continuous", estimator_name: "ols_g_computation", status: "ESTIMATED",
    // Deliberately inconsistent means: the UI must show estimated_effect as given, never recompute it.
    estimated_target_mean: 100, estimated_baseline_mean: 1, estimated_effect: -3.0613,
    ci_lower: -3.0732, ci_upper: -3.0517, bootstrap_method: "moving_block_bootstrap", bootstrap_success_count: 200,
    bootstrap_requested_count: 200, bootstrap_success_rate: 1, n_rows_used: 5000, diagnostics: { condition_number: 12.5 },
    assumptions: ["as"], limitations: ["li"], reasoning: ["Estimated via GAC set"], model_id: "m1", ...over,
  },
});
