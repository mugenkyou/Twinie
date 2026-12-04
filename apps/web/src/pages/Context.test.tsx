import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { Context } from "./Context";
import { SessionProvider } from "../state";
import { DATASET } from "../test/fixtures";

const fetchMock = vi.fn();
beforeEach(() => { fetchMock.mockReset(); vi.stubGlobal("fetch", fetchMock); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

/** Route by method + path; anything unlisted is an empty list so unrelated panels stay quiet. */
const NO_SPEC = { dataset_id: "x", spec_id: null, spec_version: null, dataset_fingerprint: "f", capabilities: {}, advisory: [] };
function routes(map: Record<string, unknown>) {
  const all = { [`GET /datasets/${DATASET.dataset_id}/capabilities`]: NO_SPEC, ...map };
  fetchMock.mockImplementation((url: string, init?: RequestInit) => {
    const key = `${init?.method ?? "GET"} ${url.replace("/api", "")}`;
    const hit = Object.entries(all).find(([k]) => key === k);
    return Promise.resolve(new Response(JSON.stringify(hit ? hit[1] : []), { status: 200 }));
  });
}
const show = () => render(<SessionProvider initial={{ datasets: [DATASET], dataset: DATASET }}><Context /></SessionProvider>);
const ID = DATASET.dataset_id;

describe("Data context page", () => {
  it("asks for a dataset when none is selected", () => {
    render(<SessionProvider><Context /></SessionProvider>);
    expect(screen.getByText("Load a dataset first")).toBeTruthy();
  });

  it("shows what is and is not possible, and that a specification is not evidence", async () => {
    routes({ [`GET /datasets/${ID}/capabilities`]: {
      dataset_id: ID, spec_id: "spec_1", spec_version: 2, dataset_fingerprint: "f",
      capabilities: { discovery: { status: "SUPPORTED", reasons: [] }, identification: { status: "REQUIRES_EVIDENCE", reasons: ["depends on the graph"] },
        intervention_recommendation: { status: "UNSUPPORTED", reasons: ["no controllable variable declared"] } },
      advisory: ["Roles were taken only from the declaration, not inferred from variable names."] } });
    show();
    const table = await screen.findByTestId("capabilities");
    expect(table.textContent).toContain("no controllable variable declared");
    expect(screen.getByText(/version 2/)).toBeTruthy();
    expect(screen.getByText(/A specification is a declaration, not evidence/)).toBeTruthy();
  });

  it("aligns events and says alignment is not causal evidence; events are never graph edges", async () => {
    routes({
      [`GET /datasets/${ID}/events`]: [{ event_set_id: "evt_1", created_at: "x", source: "CMMS", timezone: "UTC", event_count: 2, rejected_count: 1, duplicate_count: 0 }],
      [`POST /datasets/${ID}/events/evt_1/align`]: { event_set_id: "evt_1", rejected_count: 1, duplicate_count: 0, placed: [{ source_index: 0, kind: "alarm", variable: null, row: 3, row_range: [3, 4], ambiguous_row: true }],
        outside_dataset: [], rows_with_multiple_events: [], ambiguous_count: 1, interpretation: "Alignment is not evidence that an event caused a change in any variable." } });
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Align to telemetry" }));
    const out = await screen.findByTestId("alignment");
    expect(out.textContent).toContain("1 placed");
    expect(out.textContent).toContain("1 with an uncertain row");
    expect(out.textContent).toContain("not evidence that an event caused");
    expect(screen.getByText(/never added to the causal graph/)).toBeTruthy();
  });

  it("compares exactly two snapshots and flags unresolved edges and configuration as possible causes", async () => {
    const snap = (id: string) => ({ snapshot_id: id, created_at: "x", label: id, report_id: "r", status: "SUCCESS", edge_count: 2, spec_version: 1, algorithm: "fci", ci_test: "fisherz", regime: { label: null, window: null } });
    routes({
      [`GET /datasets/${ID}/snapshots`]: [snap("snap_a"), snap("snap_b")],
      "POST /snapshots/compare": { status: "CONFIGURATION_OR_VARIABLES_DIFFER", interpretation: "Structural differences between discovered graphs are descriptive.", notes: ["discovery configuration differs (['alpha'])"],
        counts: { unchanged: 0, added: 0, removed: 0, mark_changed: 1, not_comparable: 0 },
        changes: [{ variables: ["a", "b"], change: "mark_changed", baseline: "a o-o b", other: "a --> b", uncertain: true, possible_explanations: ["configuration differs"], resolution: "refined" }] } });
    show();
    const compare = await screen.findByRole("button", { name: /Compare selected/ });
    fireEvent.click(compare);
    expect(fetchMock.mock.calls.some(([u]) => String(u).includes("/snapshots/compare"))).toBe(false); // nothing selected: no request
    fireEvent.click(await screen.findByLabelText("select snap_a"));
    fireEvent.click(screen.getByLabelText("select snap_b"));
    fireEvent.click(compare);
    const out = await screen.findByTestId("comparison");
    expect(out.textContent).toContain("an endpoint is unresolved; configuration differs");
    expect(out.textContent).toContain("mark changed (refined)");
    expect(screen.getByText("A difference is not a mechanism change")).toBeTruthy();
  });

  it("offers approval only for an identified recommendation, and never claims execution", async () => {
    const base = { recommendation_id: "rec_1", treatment: "coolant_setpoint", outcome: "temperature", baseline_value: 22.5, candidates: [], selected: null, reasons: [],
      approval: { policy: "Twinie does not execute interventions." }, visible_limits: { tier_meaning: "x", reversible_as_stated_by_requester: null } };
    routes({ [`POST /datasets/${ID}/recommendations`]: { ...base, tier: "UNSUPPORTED", status: "NOT_SUPPORTED", reasons: ["the effect is not identified"] } });
    show();
    fireEvent.change(await screen.findByLabelText(/Candidate values/), { target: { value: "26" } });
    fireEvent.change(screen.getByLabelText(/by at least/), { target: { value: "2" } });
    fireEvent.click(screen.getByRole("button", { name: "Screen candidates" }));
    const out = await screen.findByTestId("recommendation");
    expect(out.textContent).toContain("the effect is not identified");
    expect(screen.queryByRole("button", { name: "Record approval" })).toBeNull();
    expect(out.textContent).toContain("Twinie does not execute interventions.");
    cleanup();
    routes({ [`POST /datasets/${ID}/recommendations`]: { ...base, tier: "IDENTIFIED", status: "RECOMMENDED" } });
    show();
    fireEvent.change(await screen.findByLabelText(/Candidate values/), { target: { value: "26" } });
    fireEvent.change(screen.getByLabelText(/by at least/), { target: { value: "2" } });
    fireEvent.click(screen.getByRole("button", { name: "Screen candidates" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Record approval" })).toBeTruthy());
    expect(screen.getByRole("button", { name: "Record approval" }).getAttribute("aria-disabled")).toBe("true"); // needs a name
  });
});
