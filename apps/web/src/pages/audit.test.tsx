import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { api } from "../api/client";
import { Context } from "./Context";
import { Discovery } from "./Discovery";
import { Graph } from "./Graph";
import { Telemetry } from "./Telemetry";
import { SessionProvider, useSession } from "../state";
import { DATASET } from "../test/fixtures";

const fetchMock = vi.fn();
beforeEach(() => { fetchMock.mockReset(); vi.stubGlobal("fetch", fetchMock); vi.spyOn(window, "scrollTo").mockImplementation(() => {}); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });
const ok = (body: unknown) => Promise.resolve(new Response(JSON.stringify(body), { status: 200 }));

describe("audit regressions", () => {
  it("names the offending field in a 422 validation message", async () => {
    fetchMock.mockResolvedValue(new Response(JSON.stringify({ detail: [{ loc: ["body", "seed"], msg: "Input should be greater than or equal to 0" }] }), { status: 422 }));
    await expect(api.loadSimulator(-1, 100)).rejects.toThrow("seed: Input should be greater than or equal to 0");
  });

  it("rejects an invalid simulator seed in the form instead of silently using the default", async () => {
    fetchMock.mockImplementation(() => ok([]));
    render(<SessionProvider><Telemetry /></SessionProvider>);
    fireEvent.change(screen.getByLabelText("Simulator seed"), { target: { value: "abc" } });
    fireEvent.click(screen.getByRole("button", { name: "Load simulator telemetry" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Seed must be a whole number");
    expect(fetchMock.mock.calls.some(([u]) => String(u).includes("/datasets/simulator"))).toBe(false);
  });

  it("drops the routing recommendation when another dataset is selected", async () => {
    const other = { ...DATASET, dataset_id: "ds_other", label: "other" };
    const sel = { ...DATASET };
    const decision = { decision_id: "rd_1", created_at: "", dataset_id: "ds_abc", router: "adaptive_rules_v1", adaptive: true, status: "abstained",
      selected: null, selected_candidate: null, sufficiently_supported: false, support_reasons: [], rationale: ["r"], candidates: [], rejected: [],
      assumptions: [], assumptions_to_confirm: [], missing_inputs: [], limitations: [], warnings: [], estimation_pathway: null, evidence: "", score_note: "",
      fixed_router_selected: null, inputs: {}, memory: { error: null, claims: [], contradictions: [] }, acceptances: [], outcomes: [], accepted: false };
    fetchMock.mockImplementation((url: string) => url.endsWith("/routing/discovery") ? ok(decision) : ok([]));
    function Switch() { const { selectDataset } = useSession(); return <button onClick={() => selectDataset(other)}>switch dataset</button>; }
    render(<SessionProvider initial={{ datasets: [sel, other], dataset: sel }}><Switch /><Discovery /></SessionProvider>);
    fireEvent.click(screen.getByRole("button", { name: "Get recommendation" }));
    await screen.findByTestId("route-decision");
    fireEvent.click(screen.getByRole("button", { name: "switch dataset" }));
    await waitFor(() => expect(screen.queryByTestId("route-decision")).toBeNull());
  });

  it("validates regime window integers in Telemetry instead of sending null", async () => {
    fetchMock.mockImplementation(() => ok({ offset: 0, columns: DATASET.columns, rows: [], series: {}, series_stride: 1 }));
    render(<SessionProvider initial={{ datasets: [DATASET], dataset: DATASET }}><Telemetry /></SessionProvider>);
    fireEvent.change(screen.getByLabelText("Reference start"), { target: { value: "abc" } });
    fireEvent.click(screen.getByRole("button", { name: "Compare windows" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Reference start must be a whole number");
    expect(fetchMock.mock.calls.some(([u]) => String(u).includes("/regime"))).toBe(false);
  });

  it("surfaces a clear error when Data context JSON input is malformed", async () => {
    fetchMock.mockImplementation((url: string) =>
      url.includes("/capabilities")
        ? ok({ dataset_id: DATASET.dataset_id, spec_id: null, spec_version: null, dataset_fingerprint: "f", capabilities: {}, advisory: [] })
        : ok([]));
    render(<SessionProvider initial={{ datasets: [DATASET], dataset: DATASET }}><Context /></SessionProvider>);
    fireEvent.change(await screen.findByLabelText("Specification (JSON)"), { target: { value: "{bad json" } });
    fireEvent.click(screen.getByRole("button", { name: "Save specification" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Specification must be valid JSON");
    expect(fetchMock.mock.calls.some(([u]) => String(u).includes("/specification"))).toBe(false);
  });

  it("links the Graph empty state directly to Discovery", () => {
    function Probe() {
      const { page } = useSession();
      return <span data-testid="page-now">{page}</span>;
    }
    render(<SessionProvider initialPage="graph"><Probe /><Graph /></SessionProvider>);
    fireEvent.click(screen.getByRole("button", { name: "Go to Discovery" }));
    expect(screen.getByTestId("page-now").textContent).toBe("discovery");
  });
});
