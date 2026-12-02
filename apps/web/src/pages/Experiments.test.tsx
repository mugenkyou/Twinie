import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { Experiments } from "./Experiments";
import { ExecutionStudio } from "../components/ExecutionStudio";
import { RoutingInspector } from "../components/RoutingInspector";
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
      fixed_router_selected: { ...sel, ci_test: "kci" }, inputs: { rows: 5 }, assumptions: [], warnings: [], memory: { error: null, claims: [], contradictions: [] },
      acceptances: [], outcomes: [], accepted: false, score_note: "note" } as unknown as RouteDecision;
    render(<RoutingInspector d={d} />);
    const rows = screen.getByTestId("routing-candidates").querySelectorAll("tbody tr");
    expect(rows[0].textContent).toContain("B");  // ranked first although listed second
    expect(screen.getByTestId("routing-support").textContent).toContain("Not sufficiently supported: regime unverified");
    expect(screen.getByText(/The routers disagree on/).textContent).toContain("ci_test");
    expect(screen.getByTestId("routing-after").textContent).toContain("Not accepted yet");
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
