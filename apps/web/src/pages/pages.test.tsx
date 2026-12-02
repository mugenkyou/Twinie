import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { Discovery, describeAssumptions } from "./Discovery";
import { Intervention } from "./Intervention";
import { Results } from "./Results";
import { History, InvestigationReport } from "./History";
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
      url.endsWith("/api/discovery") ? ok(discovery(true)) : ok({ dataset_id: "ds_abc", report_id: "rep_1", model_id: "m1", scm: {} }));
    render(<SessionProvider initial={{ datasets: [DATASET], dataset: DATASET }}><Discovery /></SessionProvider>);
    expect((screen.getByLabelText("CI test") as HTMLSelectElement).value).toBe("kci");
    expect((screen.getByLabelText("Enforce setpoint tiers") as HTMLInputElement).checked).toBe(false);

    fireEvent.change(screen.getByLabelText("CI test"), { target: { value: "fisherz_power" } });
    fireEvent.change(screen.getByLabelText("Min detectable effect"), { target: { value: "0.1" } });
    fireEvent.click(screen.getByLabelText("Enforce setpoint tiers"));
    const run = screen.getByRole("button", { name: "Run causal discovery" });
    expect(run.getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(run);
    expect(fetchMock).not.toHaveBeenCalled();

    fireEvent.click(screen.getByLabelText("Acknowledge setpoint exogeneity"));
    fireEvent.click(run);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/discovery");
    expect(JSON.parse(init.body)).toMatchObject({ dataset_id: "ds_abc", ci_test: "fisherz_power", min_detectable_effect: 0.1,
      enforce_setpoint_tiers: true, acknowledge_setpoint_exogeneity: true, max_samples: 400 });
    await screen.findByTestId("exogeneity-banner");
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
