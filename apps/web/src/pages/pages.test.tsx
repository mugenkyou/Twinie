import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { Discovery, describeAssumptions } from "./Discovery";
import { Intervention } from "./Intervention";
import { Results } from "./Results";
import { History, InvestigationReport } from "./History";
import { Memory, MemoryContextView } from "./Memory";
import type { Investigation } from "../api/types";
import { SessionProvider } from "../state";
import { DATASET, IDENT, discovery, estimate } from "../test/fixtures";

const fetchMock = vi.fn();
beforeEach(() => { fetchMock.mockReset(); vi.stubGlobal("fetch", fetchMock); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const ok = (body: unknown) => Promise.resolve(new Response(JSON.stringify(body), { status: 200 }));

describe("Discovery page", () => {
  it("keeps engine defaults and requires explicit acknowledgement before enabling setpoint tiers", async () => {
    fetchMock.mockImplementation((url: string) =>
      url.includes("/routing/decisions") ? ok([])
        : url.endsWith("/api/discovery") ? ok(discovery(true)) : ok({ dataset_id: "ds_abc", report_id: "rep_1", model_id: "m1", scm: {} }));
    render(<SessionProvider initial={{ datasets: [DATASET], dataset: DATASET }}><Discovery /></SessionProvider>);
    const discoveryCalls = () => fetchMock.mock.calls.filter(([u]) => u === "/api/discovery");
    expect((screen.getByLabelText("CI test") as HTMLSelectElement).value).toBe("kci");
    expect((screen.getByLabelText("Enforce setpoint tiers") as HTMLInputElement).checked).toBe(false);

    fireEvent.change(screen.getByLabelText("CI test"), { target: { value: "fisherz_power" } });
    fireEvent.change(screen.getByLabelText("Min detectable effect"), { target: { value: "0.1" } });
    fireEvent.click(screen.getByLabelText("Enforce setpoint tiers"));
    const run = screen.getByRole("button", { name: "Run causal discovery" });
    expect(run.getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(run);
    expect(discoveryCalls()).toHaveLength(0);

    fireEvent.click(screen.getByLabelText("Acknowledge setpoint exogeneity"));
    fireEvent.click(run);
    await waitFor(() => expect(discoveryCalls()).toHaveLength(1));
    const [, init] = discoveryCalls()[0];
    expect(JSON.parse(init.body)).toMatchObject({ dataset_id: "ds_abc", ci_test: "fisherz_power", min_detectable_effect: 0.1,
      enforce_setpoint_tiers: true, acknowledge_setpoint_exogeneity: true, max_samples: 400 });
    await screen.findByTestId("exogeneity-banner");
  });

  it("shows an adaptive decision, needs explicit acceptance, and links the run to it", async () => {
    const selected = { algorithm: "fci", ci_test: "kci", alpha: 0.05, max_samples: 400, seed: 42, enforce_setpoint_tiers: false,
      min_failure_events: 15, subsampling_strategy: "uniform_random", min_detectable_effect: 0.05, effective_sample_size: true };
    const decision = { decision_id: "rd_1", created_at: "2026-12-02T00:00:00+00:00", dataset_id: "ds_abc", router: "adaptive_rules_v1",
      adaptive: true, status: "recommended", selected, selected_candidate: "fci_kci", sufficiently_supported: false,
      support_reasons: ["no comparable evaluation evidence"], rationale: ["Fell back to the engine default."],
      candidates: [{ key: "fci_kci", label: "fci / kci", config: selected, eligible: true, reasons: [], assumptions: [], evidence: null,
        evidence_applies: false, rank: 1, rank_key: [1, 0, 0, 2, 0] },
        { key: "pc_fisherz", label: "pc / fisherz", config: selected, eligible: false, reasons: ["PC assumes causal sufficiency."],
          assumptions: [], evidence: null, evidence_applies: false, rank: null, rank_key: null }],
      rejected: [], assumptions: ["one regime"], assumptions_to_confirm: ["Setpoint exogeneity: confirm only if..."],
      missing_inputs: [], limitations: ["x"], warnings: [], estimation_pathway: null, evidence: "doc.md", score_note: "Not a probability.",
      fixed_router_selected: selected, inputs: {}, memory: { error: null, claims: [], contradictions: [] },
      acceptances: [], outcomes: [], accepted: false };
    fetchMock.mockImplementation((url: string) =>
      url.endsWith("/routing/discovery") ? ok(decision)
        : url.endsWith("/accept") ? ok({ ...decision, accepted: true })
        : url.includes("/routing/decisions") ? ok([])
        : url.endsWith("/api/discovery") ? ok(discovery(false)) : ok({ dataset_id: "ds_abc", report_id: "rep_1", model_id: "m1", scm: {} }));
    render(<SessionProvider initial={{ datasets: [DATASET], dataset: DATASET }}><Discovery /></SessionProvider>);
    fireEvent.click(screen.getByRole("button", { name: "Get recommendation" }));
    const box = await screen.findByTestId("route-decision");
    expect(box.textContent).toContain("Not sufficiently supported");
    expect(box.textContent).toContain("PC assumes causal sufficiency.");
    expect(box.textContent).toContain("Assumptions only you can confirm");
    fireEvent.click(screen.getByRole("button", { name: /Accept and apply/ }));
    await screen.findByRole("button", { name: "Accepted and applied to form" });
    const accept = fetchMock.mock.calls.find(([u]) => u.endsWith("/accept"))!;
    expect(JSON.parse(accept[1].body)).toEqual({ acknowledge_setpoint_exogeneity: false });
    fireEvent.click(screen.getByRole("button", { name: "Run causal discovery" }));
    await waitFor(() => expect(fetchMock.mock.calls.some(([u]) => u === "/api/discovery")).toBe(true));
    const run = fetchMock.mock.calls.find(([u]) => u === "/api/discovery")!;
    expect(JSON.parse(run[1].body)).toMatchObject({ routing_decision_id: "rd_1", ci_test: "kci", enforce_setpoint_tiers: false });
  });

  it("states the exogeneity assumption only when tiers are on", () => {
    const base = { algorithm: "fci" as const, ci_test: "fisherz_power" as const, alpha: 0.05, max_samples: 400, seed: 42,
      min_detectable_effect: 0.05, effective_sample_size: true, acknowledge_setpoint_exogeneity: false };
    expect(describeAssumptions({ ...base, enforce_setpoint_tiers: false }).join(" ")).not.toMatch(/exogenous/);
    expect(describeAssumptions({ ...base, enforce_setpoint_tiers: true }).join(" ")).toMatch(/no observed or latent causes/);
  });
});

describe("Intervention page", () => {
  it("disables estimation unless identification succeeded", async () => {
    fetchMock.mockImplementation((url: string) => url.includes("/preview") ? ok({ series: {} }) : ok({
      dataset_id: "ds_abc", report_id: "rep_1", model_id: "m1", identification_id: "id_1",
      identification: { ...IDENT, treatment: "temperature", outcome: "failure", status: "UNSUPPORTED", adjustment_set: null } }));
    render(<SessionProvider initial={{ datasets: [DATASET], dataset: DATASET, discovery: discovery(false),
      model: { dataset_id: "ds_abc", report_id: "rep_1", model_id: "m1", scm: {} } }}><Intervention /></SessionProvider>);
    fireEvent.change(screen.getByLabelText("Treatment"), { target: { value: "temperature" } });
    fireEvent.change(screen.getByLabelText("Outcome"), { target: { value: "failure" } });
    fireEvent.click(screen.getByRole("button", { name: "Run identification" }));
    await screen.findByText("Estimation is unavailable");
    expect(screen.getByRole("button", { name: "Estimate causal effect" }).getAttribute("aria-disabled")).toBe("true");
    expect(fetchMock.mock.calls.some(([u]) => String(u).endsWith("/api/estimates"))).toBe(false);
  });
});

describe("Results page", () => {
  it("shows the exogeneity assumption prominently with an estimate", () => {
    render(<SessionProvider initial={{ datasets: [DATASET], dataset: DATASET, discovery: discovery(true),
      model: { dataset_id: "ds_abc", report_id: "rep_1", model_id: "m1", scm: {} },
      identification: { dataset_id: "ds_abc", report_id: "rep_1", model_id: "m1", identification_id: "id_1", identification: IDENT },
      estimate: estimate() }}><Results onOpenInvestigation={() => undefined} /></SessionProvider>);
    expect(screen.getAllByTestId("exogeneity-banner").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByTestId("effect-value").textContent).toBe("-3.0613");
  });
});

describe("Saved investigation report", () => {
  const inv = (integrity: Investigation["integrity"]): Investigation => ({
    investigation_id: "inv_1", title: "Saved", created_at: "2026-12-02T00:00:00+00:00", dataset_id: DATASET.dataset_id,
    report_id: "rep_1", model_id: "m1", identification_id: "id_1", estimate_id: "est_1", treatment: "coolant_setpoint",
    outcome: "temperature", identification_status: "IDENTIFIED", estimate_status: "ESTIMATED", ci_test: "fisherz_power",
    setpoint_exogeneity_assumed: true, integrity, notes: null, dataset: DATASET, discovery: discovery(true), scm: {},
    identification: IDENT, estimate: estimate(), data_quality: null, regime: null,
  });

  it("is marked as a read-only historical record, distinct from a live analysis", () => {
    render(<InvestigationReport inv={inv("ok")} />);
    expect(screen.getByTestId("saved-record-banner").textContent).toContain("not a live analysis");
    expect(screen.getByTestId("integrity").textContent).toBe("ok");
    expect(screen.getByTestId("saved-record-banner").querySelector('[role="note"]')).not.toBeNull();
  });

  it("warns loudly when the file was modified after saving", () => {
    render(<InvestigationReport inv={inv("mismatch")} />);
    expect(screen.getByTestId("integrity").textContent).toBe("mismatch");
    expect(screen.getByTestId("saved-record-banner").querySelector('[role="alert"]')?.textContent).toContain("modified after it was saved");
  });

  it("shows loading, then the empty state, for history", async () => {
    let resolve: (r: Response) => void = () => {};
    fetchMock.mockImplementation(() => new Promise<Response>((r) => { resolve = r; }));
    render(<History openId={null} onOpen={() => {}} />);
    expect(screen.getByRole("status").textContent).toContain("Loading investigations");
    resolve(new Response("[]", { status: 200 }));
    await waitFor(() => expect(screen.getByText(/No investigations saved yet/)).toBeTruthy());
  });
});

describe("Causal memory", () => {
  const claim = {
    claim_id: "cl_1", treatment: "coolant_setpoint", outcome: "temperature", status: "contested" as const,
    status_reason: "Opposing effect directions that recorded metadata does not explain", directions: ["negative", "positive"],
    evidence_ids: ["ev_a", "ev_b"], excluded_evidence_ids: [], warnings: ["regime warning"],
    history: [{ at: "2026-12-02T00:00:00+00:00", from_status: null, to_status: "supported" as const, reason: "first", trigger: "ev_a" },
      { at: "2026-12-03T00:00:00+00:00", from_status: "supported" as const, to_status: "contested" as const, reason: "second", trigger: "ev_b" }],
    contradictions: [{ claim_id: "cl_1", evidence_a: "ev_a", evidence_b: "ev_b", directions: ["negative", "positive"],
      kind: "genuine_disagreement" as const, explanation: "both intervals exclude zero", regime: { verdict: "compatible" as const, reasons: [] } }],
    evidence: [], regime_vs_current: {},
  };

  it("lists claims, opens history and shows contradictions", async () => {
    fetchMock.mockImplementation((url: string) => url.includes("/contradictions") ? ok(claim.contradictions)
      : ok({ claims: [claim], sync: {}, compared_with_dataset: null }));
    render(<Memory onOpenInvestigation={() => undefined} />);
    const table = await screen.findByTestId("claims-table");
    expect(table.textContent).toContain("contested");
    fireEvent.change(screen.getByLabelText("Memory treatment"), { target: { value: "coolant_setpoint" } });
    fireEvent.click(screen.getByRole("button", { name: "Search memory" }));
    await waitFor(() => expect(fetchMock.mock.calls.some(([u]) => String(u) === "/api/memory/claims?treatment=coolant_setpoint")).toBe(true));
    fireEvent.click(await screen.findByText("coolant_setpoint → temperature"));
    expect((await screen.findByTestId("claim-history")).textContent).toContain("supported → contested");
    expect(screen.getAllByTestId("contradictions")[0].textContent).toContain("Genuine disagreement");
  });

  it("shows advisory context, and a memory failure without hiding the result", () => {
    const { unmount } = render(<MemoryContextView ctx={{ advisory: true, note: "Advisory only", claims: [claim],
      contradictions_with_current: [], warnings: ["from a different regime"], error: null }} />);
    expect(screen.getByTestId("memory-context").textContent).toContain("from a different regime");
    unmount();
    render(<MemoryContextView ctx={{ advisory: true, note: "", claims: [], contradictions_with_current: [], warnings: [], error: "Causal memory unavailable: disk" }} />);
    expect(screen.getByText(/analysis above is unaffected/)).toBeTruthy();
  });
});
