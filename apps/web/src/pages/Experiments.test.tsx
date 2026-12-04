import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { Experiments } from "./Experiments";
import { ExecutionStudio } from "../components/ExecutionStudio";
import { RoutingInspector } from "../components/RoutingInspector";
import { RoutingGraph } from "../components/RoutingGraph";
import { SessionProvider } from "../state";
import type { ExecutionRecord, RouteDecision } from "../api/types";
import { discovery } from "../test/fixtures";

const fetchMock = vi.fn();
beforeEach(() => { fetchMock.mockReset(); vi.stubGlobal("fetch", fetchMock); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const ok = (body: unknown) => Promise.resolve(new Response(JSON.stringify(body), { status: 200 }));

const NAMES = ["dataset", "quality", "regime", "routing", "discovery", "model", "identification", "estimation", "diagnostics", "memory", "persistence"];
const record = (over: Partial<ExecutionRecord> = {}): ExecutionRecord => ({
  run_id: "run_aaaaaaaaaaaa", execution_version: "execution_v1", workflow_version: "w", dataset_id: "ds", dataset_fingerprint: "a".repeat(64),
  treatment: "t", outcome: "y", configuration_fingerprint: "b".repeat(64), canonical_configuration: null,
  started_at: "2026-12-03T00:00:00.000000+00:00", finished_at: "2026-12-03T00:00:02.000000+00:00", duration_ms: 2000, overall_status: "ABSTAINED",
  headline: "No identified effect.", graph: { nodes: NAMES, edges: NAMES.slice(1).map((n, i) => [NAMES[i], n]) }, warnings: [], failures: [],
  abstentions: [{ stage: "identification", reason: "not identified" }],
  stages: NAMES.map((n, i) => ({ stage_id: `run_aaaaaaaaaaaa:${n}`, stage_name: n, status: i < 6 ? "COMPLETED" : i === 6 ? "ABSTAINED" : "SKIPPED",
    started_at: i < 7 ? `2026-12-03T00:00:0${i / 4 | 0}.${i}00000+00:00` : null, finished_at: i < 7 ? `2026-12-03T00:00:0${i / 4 | 0}.${i}50000+00:00` : null,
    duration_ms: i < 7 ? 50 : null, dependencies: [], summary: `${n} done`, input_reference: null, output_reference: null, configuration: null,
    evidence: [], assumptions: [], warnings: [], error: null, skip_reason: i > 6 ? "identification abstained" : null })),
  events: [], ...over,
});

describe("Execution studio", () => {
  it("shows abstained and skipped stages distinctly, with a glyph as well as colour, and inspects a stage", () => {
    render(<ExecutionStudio rec={record()} />);
    expect(screen.getByTestId("exec-node-identification").getAttribute("data-status")).toBe("ABSTAINED");
    expect(screen.getByTestId("exec-node-estimation").getAttribute("data-status")).toBe("SKIPPED");
    expect(screen.getByTestId("exec-node-identification").textContent).toContain("⊘");
    expect(screen.getByTestId("stage-inspector").textContent).toContain("Abstained");  // first non-completed stage is preselected
    fireEvent.click(screen.getByTestId("exec-node-estimation"));
    expect(screen.getByTestId("stage-inspector").textContent).toContain("Skipped because: identification abstained");
    expect(screen.getByTestId("exec-dag").querySelectorAll("[data-testid^=exec-node-]")).toHaveLength(NAMES.length);
    expect(screen.getByRole("button", { name: "Fit graph to view" })).toBeTruthy();
  });
  it("marks where the run stopped and shows each stage's own summary", () => {
    render(<ExecutionStudio rec={record()} />);
    expect(screen.getByTestId("exec-dag").textContent).toContain("■ stopped here");
    expect(screen.getByTestId("exec-node-identification").textContent).toContain("identification done");
    expect(screen.getByTestId("exec-node-identification").querySelector("title")?.textContent).toContain("Abstained");
    expect(screen.getByTestId("execution-studio").textContent).toContain("not the causal graph");
  });
  it("labels the routing approval gate when the run waits for input", () => {
    const r = record({ overall_status: "AWAITING_INPUT" });
    r.stages = r.stages.map((s) => ({ ...s, status: s.stage_name === "routing" ? "AWAITING_INPUT" : ["dataset", "quality", "regime"].includes(s.stage_name) ? "COMPLETED" : "SKIPPED" }));
    render(<ExecutionStudio rec={r} />);
    expect(screen.getByTestId("exec-dag").textContent).toContain("approval gate: waiting for you");
  });
  it("labels an interrupted run as interrupted rather than running", () => {
    render(<ExecutionStudio rec={record({ overall_status: "FAILED", interrupted: true })} />);
    expect(screen.getByTestId("exec-overall").textContent).toContain("Interrupted");
  });
});

describe("Routing inspector", () => {
  it("lists every candidate in the router's order and flags disagreement with the fixed router", () => {
    const sel = discovery(true).config;
    const d = { decision_id: "rd_1", router: "adaptive_rules_v1", adaptive: true, status: "recommended", selected: sel, selected_candidate: "b",
      sufficiently_supported: false, support_reasons: ["regime unverified"], rationale: ["because"], rejected: [{ config: "kci", reason: "too slow" }],
      candidates: [{ key: "a", label: "A", eligible: false, reasons: ["no"], rank: null, evidence_applies: false },
        { key: "b", label: "B", eligible: true, reasons: [], rank: 1, evidence_applies: true }],
      fixed_router_selected: { ...sel, ci_test: "kci" }, inputs: { rows: 5 }, assumptions: [], assumptions_to_confirm: [], missing_inputs: [], limitations: [], warnings: [], memory: { error: null, claims: [], contradictions: [] },
      acceptances: [], outcomes: [], accepted: false, score_note: "note" } as unknown as RouteDecision;
    render(<RoutingInspector d={d} />);
    const rows = screen.getByTestId("routing-candidates").querySelectorAll("tbody tr");
    expect(rows[0].textContent).toContain("B");  // ranked first although listed second
    expect(screen.getByTestId("routing-support").textContent).toContain("Not sufficiently supported: regime unverified");
    expect(screen.getByText(/The routers disagree on/).textContent).toContain("ci_test");
    expect(screen.getByTestId("routing-after").textContent).toContain("Not accepted yet");
  });
});

const cand = (key: string, eligible: boolean, rank: number | null, reasons: string[], applies = false) =>
  ({ key, label: `cfg ${key}`, eligible, reasons, rank, evidence_applies: applies, assumptions: ["a1"], config: discovery(false).config,
    evidence: applies ? { recovered: 70, of: 120, nonnull_false_identifications: 0, gated_false_claims: 0, source: "doc §4.4" } : null, rank_key: null });
const decision = (over: object = {}) => ({ decision_id: "rd_1", router: "adaptive_rules_v1", adaptive: true, status: "recommended", selected: discovery(false).config,
  selected_candidate: "b", sufficiently_supported: true, support_reasons: [], rationale: ["because"], rejected: [], assumptions: ["x"], assumptions_to_confirm: ["confirm setpoints"],
  missing_inputs: [], limitations: ["lim"], warnings: [], estimation_pathway: "g", evidence: "e", score_note: "not a probability", fixed_router_selected: null,
  inputs: { n_rows: 5000, data_quality_status: "PASS", columns: ["a"], previous_outcomes: [] }, memory: { error: null, claims: [], contradictions: [] },
  candidates: [cand("a", false, null, ["Requires the setpoint-exogeneity assumption, which was not confirmed."]), cand("b", true, 1, [], true), cand("c", true, 2, ["Eligible, ranked 2: later"])],
  acceptances: [], outcomes: [], accepted: false, ...over }) as unknown as RouteDecision;

describe("Routing graph", () => {
  it("draws selected, lower-ranked and rejected candidates from the decision, with the approval gate waiting", () => {
    render(<RoutingGraph d={decision()} />);
    expect(screen.getByTestId("rg-node-c:b").getAttribute("data-kind")).toBe("selected");
    expect(screen.getByTestId("rg-node-c:c").getAttribute("data-kind")).toBe("lower");
    expect(screen.getByTestId("rg-node-c:a").getAttribute("data-kind")).toBe("rejected");
    expect(screen.getByTestId("rg-node-approval").textContent).toContain("waiting for you");
    expect(screen.getByTestId("rg-node-discovery").textContent).toContain("not run");
    expect(document.querySelector('[data-edge="c:a>ranking"]')).toBeNull();  // a rejected branch ends; it never reaches ranking
    expect(document.querySelector('[data-edge="approval>discovery"]')).toBeNull();  // no discovery edge before approval
    expect(screen.getByText(/not a neural network/)).toBeTruthy();
    fireEvent.click(screen.getByTestId("rg-node-c:a"));
    expect(screen.getByTestId("routing-node-detail").textContent).toContain("Requires the setpoint-exogeneity assumption");
    fireEvent.click(screen.getByTestId("rg-node-c:b"));
    expect(screen.getByTestId("routing-node-detail").textContent).toContain("70 of 120");
    fireEvent.click(screen.getByTestId("rg-node-approval"));
    expect(screen.getByTestId("routing-node-detail").textContent).toContain("confirm setpoints");
  });
  it("shows inapplicable evidence honestly and an accepted decision with its discovery outcome", () => {
    const d = decision({ accepted: true, acceptances: [{}], sufficiently_supported: false, support_reasons: ["no comparable evaluation evidence"],
      candidates: [cand("b", true, 1, [], false)], outcomes: [{ report_id: "r", followed: true, discovery_status: "SUCCESS", edges: 4, created_at: "" }] });
    render(<RoutingGraph d={d} />);
    expect(screen.getByTestId("rg-node-approval").textContent).toContain("accepted");
    expect(screen.getByTestId("rg-node-discovery").textContent).toContain("SUCCESS · 4 edges");
    fireEvent.click(screen.getByTestId("rg-node-c:b"));
    expect(screen.getByTestId("routing-node-detail").textContent).toContain("No documented evaluation evidence");
    fireEvent.click(screen.getByTestId("rg-node-decision"));
    expect(screen.getByTestId("routing-node-detail").textContent).toContain("Not sufficiently supported");
  });
  it.each([["needs_input", "needs input", ["Assess data quality for this dataset before routing."]],
    ["abstained", "stopped here", ["Data quality FAILED."]]])("stops at the gates when the router says %s and does not invent later stages", (status, text, rationale) => {
    const d = decision({ status, selected: null, selected_candidate: null, candidates: [], rationale, missing_inputs: status === "needs_input" ? ["Assess data quality"] : [] });
    render(<RoutingGraph d={d} />);
    expect(screen.getByTestId("rg-node-gates").textContent).toContain(text);
    expect(screen.getByTestId("rg-node-decision").getAttribute("data-state")).toBe("none");
    expect(screen.getByTestId("rg-node-approval").textContent).toContain("not reached");
    fireEvent.click(screen.getByTestId("rg-node-gates"));
    expect(screen.getByTestId("routing-node-detail").textContent).toContain(rationale[0]);
  });
});

describe("Replay laboratory page", () => {
  const runs = [{ run_id: "run_aaaaaaaaaaaa", dataset_id: "ds", treatment: "t", outcome: "y", started_at: "2026-12-03T00:00:00", finished_at: "x",
    duration_ms: 5, overall_status: "COMPLETED", headline: "h", configuration_fingerprint: "c", dataset_fingerprint: "d" },
    { run_id: "run_bbbbbbbbbbbb", dataset_id: "ds", treatment: "t", outcome: "y", started_at: "2026-12-03T00:01:00", finished_at: "x",
      duration_ms: 5, overall_status: "COMPLETED", headline: "h", configuration_fingerprint: "c2", dataset_fingerprint: "d" }];
  const metrics = { runs: 2, by_status: { COMPLETED: 2 }, run_duration_ms: { n: 2, min: 1, max: 2, mean: 1.5, percentiles_withheld: "needs at least 20" },
    stage_duration_ms: {}, stage_status: {}, discovery_cache_hits: 0, min_samples_for_percentiles: 20, note: "n" };
  it("withholds percentiles, sends the chosen runs and states that uploaded data has no ground truth", async () => {
    let body: any = null;
    fetchMock.mockImplementation((url: string, init?: RequestInit) => {
      if (url === "/api/executions") return ok(runs);
      if (url === "/api/experiments" && init?.method === "POST") { body = JSON.parse(String(init.body)); return ok({
        experiment_id: "exp_1", mode: "compare", warnings: ["The runs used different data (dataset fingerprints differ): x"], configuration_differences: {},
        edge_differences: { only_a: [], only_b: [], changed: {} }, a: { run_id: "run_aaaaaaaaaaaa", status: "completed", edge_count: 3, ground_truth: null },
        b: { run_id: "run_bbbbbbbbbbbb", status: "completed", edge_count: 3, ground_truth: null }, ground_truth_note: "Ground-truth metrics are shown only for simulator-generated data." }); }
      if (url === "/api/experiments") return ok([]);
      if (url === "/api/metrics/operations") return ok(metrics);
      return ok({});
    });
    render(<SessionProvider><Experiments /></SessionProvider>);
    await screen.findByTestId("metrics");
    expect(screen.getByTestId("metrics").textContent).toContain("Percentiles are shown only with at least 20");
    fireEvent.click(screen.getByLabelText("Compare two runs"));
    fireEvent.change(screen.getByLabelText("Run A"), { target: { value: "run_aaaaaaaaaaaa" } });
    fireEvent.change(screen.getByLabelText("Run B"), { target: { value: "run_bbbbbbbbbbbb" } });
    fireEvent.click(screen.getByRole("button", { name: "Run experiment" }));
    await screen.findByTestId("result-compare");
    expect(body).toEqual({ mode: "compare", run_id: "run_aaaaaaaaaaaa", other_run_id: "run_bbbbbbbbbbbb" });
    expect(screen.getByText(/dataset fingerprints differ/)).toBeTruthy();
    expect(screen.getByTestId("gt-note").textContent).toContain("only for simulator-generated data");
    expect(screen.queryByText(/Skeleton precision/)).toBeNull();
    await waitFor(() => expect(screen.getByRole("button", { name: "Run experiment" })).toBeTruthy());
  });
});
