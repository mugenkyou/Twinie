import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { InvestigationPipeline } from "./InvestigationPipeline";
import { InvestigationCopilotPanel } from "./InvestigationCopilot";
import type { ExecutionRecord } from "../api/types";

const fetchMock = vi.fn();
beforeEach(() => { fetchMock.mockReset(); vi.stubGlobal("fetch", fetchMock); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const ok = (body: unknown, status = 200) => Promise.resolve(new Response(JSON.stringify(body), { status }));

const STAGES = [
  "dataset", "quality", "regime", "routing", "discovery", "model",
  "identification", "estimation", "diagnostics", "simulation", "memory", "persistence",
];

const PIPELINE_RECORD: ExecutionRecord = {
  run_id: "run_bbbbbbbbbbbb",
  execution_version: "execution_v1",
  workflow_version: "unified_investigation_v1",
  dataset_id: "ds_1",
  dataset_fingerprint: "a".repeat(64),
  treatment: "coolant_setpoint",
  outcome: "temperature",
  configuration_fingerprint: "c".repeat(64),
  canonical_configuration: null,
  started_at: "2026-12-06T00:00:00.000000+00:00",
  finished_at: "2026-12-06T00:00:02.000000+00:00",
  duration_ms: 2100,
  overall_status: "COMPLETED",
  headline: "An effect was identified and estimated.",
  graph: {
    nodes: STAGES,
    edges: [
      ["dataset", "quality"], ["quality", "regime"], ["regime", "routing"], ["routing", "discovery"],
      ["discovery", "model"], ["model", "identification"], ["identification", "estimation"],
      ["identification", "diagnostics"], ["regime", "diagnostics"],
      ["identification", "simulation"], ["estimation", "simulation"],
      ["identification", "memory"], ["estimation", "memory"],
      ["diagnostics", "persistence"], ["simulation", "persistence"], ["memory", "persistence"],
    ],
  },
  warnings: [],
  failures: [],
  abstentions: [],
  stages: STAGES.map((name) => ({
    stage_id: `run_bbbbbbbbbbbb:${name}`,
    stage_name: name,
    status: "COMPLETED",
    started_at: "2026-12-06T00:00:00.100000+00:00",
    finished_at: "2026-12-06T00:00:00.200000+00:00",
    duration_ms: name === "discovery" ? 1200 : 25,
    dependencies: [],
    summary: `${name} finished cleanly`,
    input_reference: null,
    output_reference: name === "routing"
      ? {
          candidates_evaluated: 2,
          selected_candidate: "fci_power_tiers",
          candidates: [
            { key: "fci_power_tiers", label: "fci / fisherz_power tiers", eligible: true, rank: 1, evidence_applies: true, reasons: [] },
            { key: "pc_fisherz", label: "pc / fisherz", eligible: false, rank: null, evidence_applies: false, reasons: ["Assumes causal sufficiency"] },
          ],
        }
      : null,
    configuration: null,
    evidence: [],
    assumptions: [],
    warnings: [],
    error: null,
    skip_reason: null,
  })),
  events: [],
};

describe("InvestigationPipeline", () => {
  it("renders persisted mode banner, parallel simulation/memory branches, and real NeuroRoute candidates", () => {
    render(<InvestigationPipeline rec={PIPELINE_RECORD} mode="persisted" title="Saved pipeline" />);
    const root = screen.getByTestId("execution-studio");
    expect(root.getAttribute("data-pipeline-mode")).toBe("persisted");
    expect(root.textContent).toContain("Persisted historical trace");
    expect(screen.getByTestId("exec-node-simulation")).toBeTruthy();
    expect(screen.getByTestId("exec-node-memory")).toBeTruthy();

    fireEvent.click(screen.getByTestId("exec-node-routing"));
    const insp = screen.getByTestId("stage-inspector");
    expect(insp.textContent).toContain("2 evaluated, 1 eligible, 1 rejected");
    expect(insp.textContent).toContain("Assumes causal sufficiency");
  });
});

describe("InvestigationCopilotPanel", () => {
  it("shows clear unconfigured notice and disables chat when server GEMINI_API_KEY is unset", async () => {
    fetchMock.mockImplementation((url: string) => {
      if (url.endsWith("/copilot/status")) {
        return ok({ configured: false, sdk_available: true, model: "gemini-2.5-flash", message: "Set GEMINI_API_KEY on server." });
      }
      if (url.includes("/investigations")) return ok([]);
      return ok({});
    });
    render(<InvestigationCopilotPanel datasetId="ds_1" runId="run_1" />);
    expect(await screen.findByText(/Gemini Copilot not configured/)).toBeTruthy();
    const input = screen.getByLabelText("Ask Twinie Investigation Copilot") as HTMLInputElement;
    expect(input.disabled).toBe(true);
  });

  it("sends grounded question with investigation scope, displays reply, and clears with New chat", async () => {
    fetchMock.mockImplementation((url: string, init?: RequestInit) => {
      if (url.endsWith("/copilot/status")) {
        return ok({ configured: true, sdk_available: true, model: "gemini-2.5-flash", message: "Ready" });
      }
      if (url.includes("/investigations")) {
        return ok([{ investigation_id: "inv_prev", title: "Earlier coolant check" }]);
      }
      if (url.endsWith("/copilot/chat") && init?.method === "POST") {
        const payload = JSON.parse(String(init.body));
        expect(payload.dataset_id).toBe("ds_1");
        expect(payload.run_id).toBe("run_bbbbbbbbbbbb");
        expect(payload.investigation_id).toBe("inv_curr");
        expect(payload.compare_investigation_id).toBe("inv_prev");
        return ok({ answer: "Effect is -3.82 C under PAG-GAC.", model: "gemini-2.5-flash", context_summary: {} });
      }
      return ok({});
    });

    render(<InvestigationCopilotPanel datasetId="ds_1" runId="run_bbbbbbbbbbbb" investigationId="inv_curr" />);
    await screen.findByText("Compare against saved investigation (optional)");
    fireEvent.change(screen.getByLabelText("Compare investigation"), { target: { value: "inv_prev" } });
    fireEvent.change(screen.getByLabelText("Ask Twinie Investigation Copilot"), { target: { value: "What was the causal estimate?" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(await screen.findByText("Effect is -3.82 C under PAG-GAC.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "New chat" }));
    await waitFor(() => expect(screen.queryByText("Effect is -3.82 C under PAG-GAC.")).toBeNull());
  });

  it("restores typed prompt on copilot failure instead of leaving an orphaned user bubble", async () => {
    fetchMock.mockImplementation((url: string, init?: RequestInit) => {
      if (url.endsWith("/copilot/status")) {
        return ok({ configured: true, sdk_available: true, model: "gemini-2.5-flash", message: "Ready" });
      }
      if (url.endsWith("/copilot/chat") && init?.method === "POST") {
        return Promise.resolve({
          ok: false,
          status: 502,
          json: () => Promise.resolve({ detail: "Upstream timeout" }),
        });
      }
      return ok([]);
    });

    render(<InvestigationCopilotPanel datasetId="ds_1" runId="run_1" />);
    await screen.findByText(/Gemini Assistant/);
    const input = screen.getByLabelText("Ask Twinie Investigation Copilot") as HTMLInputElement;
    fireEvent.change(input, { target: { value: "Explain failure?" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(await screen.findByText("Upstream timeout")).toBeTruthy();
    expect(input.value).toBe("Explain failure?");
    expect(screen.queryByText("Explain failure?")).toBeNull();
  });
});
