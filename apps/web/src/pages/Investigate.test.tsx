import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { Investigate } from "./Investigate";
import type { InvestigationRun, RouteDecision } from "../api/types";
import { SessionProvider } from "../state";
import { DATASET, IDENT, discovery, estimate } from "../test/fixtures";

const fetchMock = vi.fn();
beforeEach(() => { started = 0; sessionStorage.clear(); fetchMock.mockReset(); vi.stubGlobal("fetch", fetchMock); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const ok = (body: unknown) => Promise.resolve(new Response(JSON.stringify(body), { status: 200 }));

const decision = (accepted: boolean): RouteDecision => ({
  decision_id: "rd_1", created_at: "", dataset_id: "ds_abc", router: "adaptive_rules_v1", adaptive: true, status: "recommended",
  selected: { ...discovery(true).config }, selected_candidate: "fci_power_tiers", sufficiently_supported: true,
  support_reasons: [], rationale: ["Evidence applies."], candidates: [], rejected: [], assumptions: ["Setpoints exogenous."],
  assumptions_to_confirm: [], missing_inputs: [], limitations: [], warnings: [], estimation_pathway: null, evidence: "",
  score_note: "", fixed_router_selected: null, inputs: {}, memory: { error: null, claims: [], contradictions: [] },
  acceptances: [], outcomes: [], accepted,
});

const STAGES = ["dataset", "quality", "regime", "routing", "discovery", "model", "identification", "estimation", "diagnostics", "memory", "persistence"];

const base = (status: InvestigationRun["status"]): InvestigationRun => ({
  run_id: "run_1", created_at: "2026-12-03T00:00:00+00:00", title: null, workflow: "unified_investigation_v1", status,
  headline: status === "completed" ? "An effect was identified and estimated." : "Review and accept routing decision rd_1.",
  dataset_id: "ds_abc", treatment: "coolant_setpoint", outcome: "temperature",
  stages: STAGES.map((st) => ({ stage: st, status: status === "completed" || ["dataset", "quality", "regime"].includes(st) ? "ok"
    : st === "routing" ? "needs_input" : "skipped", summary: `${st} summary` })),
  abstentions: [], failures: [], assumptions: ["Setpoints exogenous."], limitations: ["Not proof of mechanism."], contradictions: [],
  setpoint_exogeneity_assumed: status === "completed", user_confirmations: { routing_decision_id: "rd_1", routing_accepted: status === "completed" },
  dataset: DATASET, quality: { dataset_id: "ds_abc", status: "PASS" } as InvestigationRun["quality"],
  regime: { fit: { verdict: "single_regime", reason: "inside the reference window" }, check: null },
  routing: decision(status === "completed"), discovery: null, graph_uncertainty: null, model_id: null, identification: null,
  estimate: null, diagnostics: null, memory_context: null, investigation_id: null,
  persistence: { investigation_id: null, run_id: "run_1", errors: [] }, integrity: "ok",
});

const completed = (): InvestigationRun => ({
  ...base("completed"), discovery: discovery(true), model_id: "m1",
  graph_uncertainty: { edges: 4, by_notation: { "-->": 1 }, definite_directed: 1, bidirected: 1, with_unresolved_endpoints: 2,
    note: "Circle endpoints are unresolved, not established mechanisms." },
  identification: { dataset_id: "ds_abc", report_id: "rep_1", model_id: "m1", identification_id: "id_1", identification: IDENT },
  estimate: { ...estimate(), contrast: "default: treatment mean + 0.5 SD versus its mean" },
  diagnostics: { conditional_slope: {
    diagnostic: "conditional_slope_v1", model: "temperature = b0 + b*machine_load + beta*coolant_setpoint + e", status: "OK",
    windows: [{ label: "reference rows 0-5000", status: "OK", n_rows: 5000, beta: -0.85, ci: [-0.86, -0.84], bootstrap_sd: 0.003,
      block_length: 1, r_squared: 0.99, residual_variation: 1, curvature_r2_gain: 0, treatment_range: [10, 35], reasons: [] }],
    comparisons: [{ reference: "reference rows 0-5000", window: "current rows 5000-10000", difference: 0.4, ci: [0.39, 0.41],
      verdict: "slope_differs", warnings: [], treatment_range_overlap: 0.9, control_mean_shift_sd: {} }],
    interpretation: "A difference is not proof that a physical mechanism changed.", assumptions: [],
    source_dataset_id: "ds_parent", windows_from: "regime_check", controls_from: "identification adjustment set",
    config: { treatment: "coolant_setpoint", outcome: "temperature", controls: ["machine_load"] } } },
  memory_context: { advisory: true, note: "Advisory only.", claims: [], contradictions_with_current: [], warnings: [], error: null },
  investigation_id: "inv_1",
});

let pending: unknown = null;
let started = 0;
const execution = (r: InvestigationRun) => ({
  run_id: "run_1", execution_version: "execution_v1", workflow_version: "unified_investigation_v1", dataset_id: "ds_abc",
  dataset_fingerprint: "a".repeat(64), treatment: r.treatment, outcome: r.outcome, configuration_fingerprint: "b".repeat(64),
  canonical_configuration: null, started_at: "2026-12-03T00:00:00.000000+00:00", finished_at: "2026-12-03T00:00:01.000000+00:00",
  duration_ms: 1000, overall_status: r.status === "completed" ? "COMPLETED" : "AWAITING_INPUT", headline: r.headline,
  graph: { nodes: STAGES, edges: STAGES.slice(1).map((s, i) => [STAGES[i], s]) }, warnings: [], failures: [], abstentions: [],
  stages: STAGES.map((n) => ({ stage_id: `run_1:${n}`, stage_name: n, status: "COMPLETED", started_at: "2026-12-03T00:00:00.000000+00:00",
    finished_at: "2026-12-03T00:00:00.100000+00:00", duration_ms: 100, dependencies: [], summary: `${n} summary`, input_reference: null,
    output_reference: null, configuration: null, evidence: [], assumptions: [], warnings: [], error: null, skip_reason: null })),
  events: [],
});

function setup(responses: Record<string, unknown>) {
  fetchMock.mockImplementation((url: string, init?: RequestInit) => {
    if (url === "/api/datasets") return ok([DATASET]);
    if (/^\/api\/investigate\/runs\/run_\d$/.test(url)) return ok(pending);
    if (url.startsWith("/api/investigate/runs")) return ok([]);
    if (url.endsWith("/accept")) return ok(decision(true));
    if (url === "/api/executions/start") {
      const body = JSON.parse(String(init?.body));
      pending = body.routing_decision_id ? responses.accepted : responses.first;
      return ok({ run_id: `run_${++started}`, status: "RUNNING" });
    }
    if (/^\/api\/executions\/run_\d$/.test(url)) return ok(execution(pending as InvestigationRun));
    return ok({});
  });
  render(<SessionProvider initial={{ datasets: [DATASET], dataset: DATASET }}><Investigate /></SessionProvider>);
}

describe("Investigate page", () => {
  it("waits for explicit acceptance and the exogeneity acknowledgement before running discovery", async () => {
    setup({ first: base("needs_acceptance"), accepted: completed() });
    fireEvent.change(screen.getByLabelText("Treatment"), { target: { value: "coolant_setpoint" } });
    fireEvent.change(screen.getByLabelText("Outcome"), { target: { value: "temperature" } });
    fireEvent.click(screen.getByRole("button", { name: "Run investigation" }));
    await screen.findByTestId("run-headline");
    const body = JSON.parse(String(fetchMock.mock.calls.find(([u]) => u === "/api/executions/start")![1].body));
    expect(body).toMatchObject({ routing_decision_id: null, setpoints_exogenous_confirmed: false, single_regime_confirmed: false });

    const accept = screen.getByRole("button", { name: "Accept recommendation and run" });
    fireEvent.click(accept);
    expect(fetchMock.mock.calls.some(([u]) => String(u).endsWith("/accept"))).toBe(false);  // tiers need the acknowledgement
    fireEvent.click(screen.getByLabelText("Acknowledge setpoint exogeneity for this run"));
    fireEvent.click(accept);
    await screen.findByTestId("slope-diagnostic");
    const acceptCall = fetchMock.mock.calls.find(([u]) => String(u).endsWith("/accept"))!;
    expect(JSON.parse(String(acceptCall[1].body))).toEqual({ acknowledge_setpoint_exogeneity: true });
  });

  it("shows every stage, the effect, uncertainty, the diagnostic caveat and history as history", async () => {
    setup({ first: completed(), accepted: completed() });
    fireEvent.change(screen.getByLabelText("Treatment"), { target: { value: "coolant_setpoint" } });
    fireEvent.change(screen.getByLabelText("Outcome"), { target: { value: "temperature" } });
    fireEvent.click(screen.getByRole("button", { name: "Run investigation" }));
    await screen.findByTestId("investigation-run");
    expect(screen.getByTestId("stages").querySelectorAll("li")).toHaveLength(STAGES.length);
    expect(screen.getByTestId("ci").textContent).toContain("-3.0732");
    expect(screen.getByTestId("exogeneity-banner")).toBeTruthy();
    expect(screen.getAllByText(/not established mechanisms/).length).toBeGreaterThan(0);
    expect(screen.getByText(/not proof that a physical mechanism changed/)).toBeTruthy();
    expect(screen.getByText(/from earlier saved investigations, not this run/)).toBeTruthy();
  });

  it("shows an empty state without telemetry and surfaces API errors", async () => {
    fetchMock.mockImplementation((url: string) => (url === "/api/datasets" ? ok([]) : ok([])));
    render(<SessionProvider><Investigate /></SessionProvider>);
    await waitFor(() => expect(screen.getByText("No telemetry loaded")).toBeTruthy());
    cleanup();
    fetchMock.mockImplementation((url: string) => url === "/api/executions/start"
      ? Promise.resolve(new Response(JSON.stringify({ detail: "Variable 'x' is not a column" }), { status: 400 }))
      : ok(url === "/api/datasets" ? [DATASET] : []));
    render(<SessionProvider initial={{ datasets: [DATASET], dataset: DATASET }}><Investigate /></SessionProvider>);
    fireEvent.change(screen.getByLabelText("Treatment"), { target: { value: "coolant_setpoint" } });
    fireEvent.change(screen.getByLabelText("Outcome"), { target: { value: "temperature" } });
    fireEvent.click(screen.getByRole("button", { name: "Run investigation" }));
    expect((await screen.findByRole("alert")).textContent).toContain("is not a column");
  });

  it("opens earlier runs read-only and links to a saved report without re-registering its model", async () => {
    const historic = completed();
    const incomplete = { ...base("needs_acceptance"), run_id: "run_2" };
    const onOpenInvestigation = vi.fn();
    fetchMock.mockImplementation((url: string) => {
      if (url === "/api/datasets") return ok([DATASET]);
      if (url.endsWith("/run_1")) return ok(historic);
      if (url.endsWith("/run_2")) return ok(incomplete);
      if (url.startsWith("/api/investigate/runs")) return ok([historic, incomplete]);
      return ok({});
    });
    render(<SessionProvider initial={{ datasets: [DATASET], dataset: DATASET }}>
      <Investigate onOpenInvestigation={onOpenInvestigation} />
    </SessionProvider>);
    const [finished, awaiting] = await screen.findAllByRole("button", { name: /^Open$/ });
    fireEvent.click(finished);
    const saved = await screen.findByRole("button", { name: "Open saved report" });
    expect(screen.getByText("Earlier run · read-only")).toBeTruthy();
    expect(fetchMock.mock.calls.some(([url]) => url === "/api/models")).toBe(false);
    fireEvent.click(saved);
    expect(onOpenInvestigation).toHaveBeenCalledWith("inv_1");
    fireEvent.click(awaiting);
    await screen.findByText(incomplete.headline, { selector: "[data-testid=run-headline]" });
    expect(screen.queryByRole("button", { name: "Accept recommendation and run" })).toBeNull();
  });
});
