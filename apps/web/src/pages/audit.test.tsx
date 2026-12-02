import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { api } from "../api/client";
import { Discovery } from "./Discovery";
import { Telemetry } from "./Telemetry";
import { SessionProvider, useSession } from "../state";
import { DATASET } from "../test/fixtures";

const fetchMock = vi.fn();
beforeEach(() => { fetchMock.mockReset(); vi.stubGlobal("fetch", fetchMock); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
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
});
