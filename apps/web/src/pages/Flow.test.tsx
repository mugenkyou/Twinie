import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { api } from "../api/client";
import { SessionProvider } from "../state";
import { DEFAULTS } from "./Discovery";
import { Setup, Start } from "./Flow";

const dataset = {
  dataset_id: "ds_1", source: "csv_upload" as const, label: "f.csv", parent_dataset_id: null, window: null, row_count: 100,
  columns: ["machine_load_setpoint", "coolant_setpoint", "temperature"], dtypes: {}, missing: {}, dataset_fingerprint: "x",
  synthetic: false, created_at: "",
};
let calls: string[];

beforeEach(() => {
  calls = [];
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  const stub = (name: keyof typeof api, value: unknown) =>
    vi.spyOn(api, name as "health").mockImplementation((async (...args: unknown[]) => {
      calls.push(name === "discover" ? `discover:${(args[0] as { enforce_setpoint_tiers: boolean }).enforce_setpoint_tiers}` : name);
      return value;
    }) as never);
  stub("uploadCsv", dataset);
  stub("preview", { dataset_id: "ds_1", offset: 0, rows: [], series: {}, series_stride: 1 });
  stub("assessQuality", { dataset_id: "ds_1", status: "PASS", n_rows: 100, n_issues: 0, issues: [] });
  stub("discover", { dataset_id: "ds_1", report_id: "r", report: { status: "SUCCESS", edges: [] } });
  stub("buildModel", { dataset_id: "ds_1", report_id: "r", model_id: "m" });
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("demo-style flow", () => {
  it("uploads the chosen CSV to the engine", async () => {
    render(<SessionProvider><Start /></SessionProvider>);
    fireEvent.change(screen.getByLabelText("Upload CSV dataset"), { target: { files: [new File(["a\n1\n"], "f.csv")] } });
    await screen.findByTestId("dataset-summary");
    expect(calls).toContain("uploadCsv");
  });

  it.each([[false], [true]])("prepares in order and enforces setpoint tiers only when acknowledged (%s)", async (ack) => {
    render(<SessionProvider initial={{ dataset, datasets: [dataset] }}><Setup /></SessionProvider>);
    fireEvent.change(screen.getByLabelText("Outcome variable"), { target: { value: "temperature" } });
    if (ack) fireEvent.click(screen.getByLabelText("Acknowledge setpoint exogeneity"));
    fireEvent.click(screen.getByRole("button", { name: "Prepare Investigation →" }));
    await waitFor(() => expect(calls).toContain("buildModel"));
    expect(calls.filter((c) => c !== "preview")).toEqual(["assessQuality", `discover:${ack}`, "buildModel"]);
    expect(api.discover).toHaveBeenCalledWith(expect.objectContaining({ ci_test: DEFAULTS.ci_test, max_samples: DEFAULTS.max_samples }));
  });
});
