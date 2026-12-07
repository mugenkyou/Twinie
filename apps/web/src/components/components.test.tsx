import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { PagGraph, edgeClass, edgeSummary } from "./PagGraph";
import { EstimateView, IdentificationView } from "./Report";
import { ExogeneityBanner } from "./ui";
import { EDGES, IDENT, VARS, edge, estimate } from "../test/fixtures";
import { api } from "../api/client";

afterEach(cleanup);
const noop = () => undefined;

describe("PagGraph", () => {
  const renderGraph = () => render(<PagGraph variables={VARS} edges={EDGES} algorithm="fci" selectedNode={null} selectedEdge={null}
                                              onSelectNode={noop} onSelectEdge={noop} />);

  it("renders every engine edge with exactly its endpoint marks", () => {
    renderGraph();
    const groups = screen.getAllByTestId("pag-edge");
    expect(groups).toHaveLength(EDGES.length);
    EDGES.forEach((e, i) => {
      const marks = [e.source_endpoint, e.target_endpoint];
      expect(groups[i].querySelectorAll('[data-mark="CIRCLE"]')).toHaveLength(marks.filter((m) => m === "CIRCLE").length);
      expect(groups[i].querySelectorAll('[data-mark="ARROW"]')).toHaveLength(marks.filter((m) => m === "ARROW").length);
    });
  });

  it("never renders an uncertain edge as a definite arrow", () => {
    renderGraph();
    const byNotation = (n: string) => screen.getAllByTestId("pag-edge").find((g) => g.getAttribute("data-notation") === n)!;
    expect(byNotation("coolant_flow o-> temperature").getAttribute("data-class")).toBe("uncertain");
    expect(byNotation("machine_load o-o pressure").querySelectorAll('[data-mark="ARROW"]')).toHaveLength(0);
    expect(byNotation("coolant_setpoint --> temperature").getAttribute("data-class")).toBe("definite");
    expect(byNotation("vibration <-> failure").getAttribute("data-class")).toBe("bidirected");
  });

  it("selects nodes on click and keyboard", () => {
    const picked: (string | null)[] = [];
    render(<PagGraph variables={VARS} edges={EDGES} algorithm="fci" selectedNode={null} selectedEdge={null}
                     onSelectNode={(v) => picked.push(v)} onSelectEdge={noop} />);
    fireEvent.click(screen.getByLabelText("Variable temperature"));
    fireEvent.keyDown(screen.getByLabelText("Variable failure"), { key: "Enter" });
    expect(picked).toEqual(["temperature", "failure"]);
  });

  it("describes uncertain edges without a causal claim", () => {
    const e = edge("a", "b", "CIRCLE", "ARROW", "a o-> b");
    expect(edgeClass(e)).toBe("uncertain");
    expect(edgeSummary(e, "fci")).toMatch(/Not a causal claim/);
    expect(edgeSummary(edge("a", "b", "TAIL", "ARROW", "a --> b"), "fci")).toMatch(/definite direction/);
    expect(edgeSummary(edge("b", "a", "ARROW", "TAIL", "b <-- a"), "fci")).toMatch(/^a → b/);
  });

  it("states that a background-knowledge direction was not learned, and never says 'causes'", () => {
    const e = edge("coolant_setpoint", "temperature", "TAIL", "ARROW", "coolant_setpoint --> temperature");
    const bk = { source: e.source, target: e.target, direction_status: "directed" as const,
      orientation_source: "background_knowledge" as const, bk_influenced_ends: ["source" as const] };
    expect(edgeSummary(e, "fci", bk)).toMatch(/not learned from the data/);
    expect(edgeSummary(e, "fci")).not.toMatch(/not learned/);
    expect(edgeSummary(e, "fci", bk)).not.toMatch(/ causes /);
    render(<PagGraph variables={VARS} edges={[e]} algorithm="fci" orientations={[bk]} selectedNode={null} selectedEdge={null}
                     onSelectNode={noop} onSelectEdge={noop} />);
    expect(screen.getByTestId("pag-edge").getAttribute("data-bk")).toBe("true");
    expect(screen.getByLabelText("Edge legend").textContent).toMatch(/supplied by background knowledge/);
  });
});

describe("ExogeneityBanner", () => {
  it("is shown only when the assumption is in force", () => {
    const { rerender } = render(<ExogeneityBanner active={false} />);
    expect(screen.queryByTestId("exogeneity-banner")).toBeNull();
    rerender(<ExogeneityBanner active />);
    expect(screen.getByTestId("exogeneity-banner").textContent).toMatch(/no observed or\s+latent causes/);
  });
});

describe("EstimateView", () => {
  it("shows the backend's effect and interval verbatim (formatted), not a recomputed contrast", () => {
    render(<EstimateView result={estimate()} />);
    expect(screen.getByTestId("effect-value").textContent).toBe("-3.0613"); // means differ by 99; ignored
    expect(screen.getByTestId("ci").textContent).toBe("[-3.0732, -3.0517]");
    expect(screen.getByTestId("effect-interval")).toBeTruthy();
  });

  it("shows an abstention with its reason and no number", () => {
    render(<EstimateView result={estimate({ status: "UNSUPPORTED", estimated_effect: null, ci_lower: null, ci_upper: null,
      reasoning: ["Graph-implied null effect contradicted by data; abstaining."] })} />);
    expect(screen.queryByTestId("effect-value")).toBeNull();
    expect(screen.queryByTestId("effect-interval")).toBeNull();
    expect(screen.getByTestId("abstention-reason").textContent).toMatch(/implied null/);
  });

  it("surfaces known coverage limitations", () => {
    render(<EstimateView result={estimate({}, ["Known limitation: intervals under-cover"])} />);
    expect(screen.getByText("Known limitation: intervals under-cover")).toBeTruthy();
  });

  it("requires confirmation and renders the counterfactual with its evidence class", async () => {
    const result = estimate({ outcome_type: "continuous", evidence_class: "SIMULATOR_ONLY" });
    const fit = vi.spyOn(api, "fitCounterfactual").mockResolvedValueOnce({
      counterfactual_id: "cf_test", evidence_class: "MODEL_BASED_COUNTERFACTUAL", abstention_reason: null,
      reference_row: 7, treatment: "coolant_setpoint", baseline_value: 22.5, target_value: 26.1, outcome: "temperature",
      adjustment_set: ["load"], reference_outcome: 70, predicted_outcome: 68, outcome_interval: [67, 69], functional_form: "additive_hinges",
      assumptions: ["Additive disturbance"], assumptions_confirmed: true, noise_handling: "Hold the disturbance fixed",
      uncertainty_interpretation: "Conditional on the selected form", limitations: ["Selection uncertainty excluded"],
      model_version: "additive-outcome-v2", synthetic: true, diagnostics: { training_rows: 400 },
      dataset_id: "ds_test", dataset_fingerprint: "123", report_id: "r_test", model_id: "m_test", identification_id: "i_test",
      estimate_id: result.estimate_id, identification_assumptions: [],
    });
    try {
      render(<EstimateView result={result} allowCounterfactual />);
      fireEvent.click(screen.getByText("Observed-row counterfactual"));
      fireEvent.change(screen.getByLabelText("Reference row (zero-based)"), { target: { value: "7" } });
      const submit = screen.getByRole<HTMLButtonElement>("button", { name: "Fit counterfactual" });
      expect(submit.disabled).toBe(true);
      fireEvent.click(screen.getByRole("checkbox"));
      fireEvent.click(submit);
      expect(await screen.findByText("MODEL BASED COUNTERFACTUAL · synthetic data")).toBeTruthy();
      expect(screen.getByText("95% model-conditional interval [67.0000, 69.0000]")).toBeTruthy();
      expect(screen.getByText("coolant_setpoint from 22.5000 to 26.1000")).toBeTruthy();
      expect(screen.getByText("Selection uncertainty excluded")).toBeTruthy();
      expect(fit).toHaveBeenCalledWith(result.estimate_id, 7, true);
    } finally {
      fit.mockRestore();
    }
  });
});

describe("IdentificationView", () => {
  it("explains a non-identified result and that it is not proof of no effect", () => {
    render(<IdentificationView ident={{ ...IDENT, status: "UNSUPPORTED", adjustment_set: null, reasoning: ["no amenable set"] }} />);
    expect(screen.getByText(/will not estimate/)).toBeTruthy();
    expect(screen.getByText(/does not mean "no effect"/)).toBeTruthy();
    expect(screen.getByText("no amenable set")).toBeTruthy();
  });

  it("flags a graph-implied null effect", () => {
    render(<IdentificationView ident={{ ...IDENT, implied_null_effect: true, adjustment_set: [] }} />);
    expect(screen.getByText("The graph implies a zero effect")).toBeTruthy();
    expect(screen.getByText("{ } (empty set)")).toBeTruthy();
  });
});
