import { useState } from "react";
import { api } from "../api/client";
import type { Counterfactual, DatasetSummary, DiscoveryResult, EstimateResult, Identification } from "../api/types";
import { Callout, Disclosure, ExogeneityBanner, KV, List, Metric, Panel, StatusBadge, fmt } from "./ui";

/** Point + interval against a zero reference. Positions backend values only; computes no statistic. */
export function EffectInterval({ effect, lo, hi, outcome }: { effect: number; lo: number; hi: number; outcome?: string }) {
  const [hover, setHover] = useState(false);
  const min = Math.min(lo, 0), max = Math.max(hi, 0);
  const pad = (max - min || Math.abs(effect) || 1) * 0.15;
  const a = min - pad, b = max + pad;
  const W = 640, x = (v: number) => 24 + ((v - a) / (b - a)) * (W - 48);
  const ticks = Array.from({ length: 5 }, (_, i) => a + ((b - a) * i) / 4);
  return (
    <div className="graph-wrap" style={{ maxWidth: 680 }}>
      <svg viewBox={`0 0 ${W} 112`} role="img" data-testid="effect-interval" style={{ background: "transparent" }}
           aria-label={`Estimated effect ${fmt(effect)}, 95% interval ${fmt(lo)} to ${fmt(hi)}`}>
        <rect x={x(Math.min(0, a))} y={14} width={Math.max(0, x(0) - x(a))} height={50} fill="var(--cream)" opacity={0.7} />
        {ticks.map((t, i) => <line key={i} x1={x(t)} x2={x(t)} y1={14} y2={64} stroke="var(--border)" />)}
        <line x1={24} x2={W - 24} y1={64} y2={64} stroke="var(--line)" />
        {ticks.map((t, i) => (
          <g key={i}>
            <line x1={x(t)} x2={x(t)} y1={64} y2={69} stroke="var(--line)" />
            <text x={x(t)} y={84} textAnchor="middle" fontSize={12} fill="var(--ink-2)">{fmt(t, 3)}</text>
          </g>
        ))}
        <line x1={x(0)} x2={x(0)} y1={10} y2={64} stroke="var(--ink)" strokeWidth={1.5} />
        <text x={x(0) + 6} y={22} fontSize={12} fill="var(--ink)" fontWeight={600}>no effect (0)</text>
        <g onMouseEnter={() => setHover(true)} onMouseLeave={() => setHover(false)}>
          <rect x={x(lo) - 4} y={28} width={Math.max(8, x(hi) - x(lo) + 8)} height={30} fill="transparent" />
          <line x1={x(lo)} x2={x(hi)} y1={43} y2={43} stroke="var(--chart-1)" strokeWidth={3} strokeLinecap="round" />
          <line x1={x(lo)} x2={x(lo)} y1={35} y2={51} stroke="var(--chart-1)" strokeWidth={2.5} />
          <line x1={x(hi)} x2={x(hi)} y1={35} y2={51} stroke="var(--chart-1)" strokeWidth={2.5} />
          <circle cx={x(effect)} cy={43} r={7.5} fill="var(--sun)" stroke="var(--ink)" strokeWidth={2} />
        </g>
        <text x={W / 2} y={106} textAnchor="middle" fontSize={12} fill="var(--ink-2)">change in {outcome ?? "outcome"} under the stated contrast</text>
      </svg>
      {hover && <div className="tooltip" style={{ left: 24, top: 0 }}>effect {fmt(effect)} · 95% CI [{fmt(lo)}, {fmt(hi)}]</div>}
    </div>
  );
}

export function IdentificationView({ ident }: { ident: Identification }) {
  return (
    <div className="stack" data-testid="identification-view">
      <div className="row">
        <StatusBadge status={ident.status} />
        <span className="mono">{ident.treatment} → {ident.outcome}</span>
        <span className="muted">· {ident.method} · rigour {ident.rigour}</span>
      </div>
      {ident.status !== "IDENTIFIED" && (
        <Callout tone="warning" title="Not identified: Twinie will not estimate this effect">
          <span>The discovered graph does not support a valid adjustment set for this pair, so any number would be a
            correlation presented as a cause. Not identified does not mean "no effect": it means this data and graph cannot
            answer the question. The identifier's reasoning is below.</span>
        </Callout>
      )}
      {ident.status === "IDENTIFIED" && ident.implied_null_effect && (
        <Callout tone="info" title="The graph implies a zero effect">
          <span>No causal path from {ident.treatment} to {ident.outcome} remains in the PAG. The estimator tests this
            implication against the data and abstains if the data contradict it (implied-null safety gate).</span>
        </Callout>
      )}
      <KV rows={[
        ["Adjustment set", ident.adjustment_set === null ? "none (not identified)" :
          ident.adjustment_set.length ? <code>{`{ ${ident.adjustment_set.join(", ")} }`}</code> : <code>{"{ } (empty set)"}</code>],
        ["Effect type", ident.effect_type],
        ["Latent confounding represented", ident.latent_confounding_represented ? "yes" : "no"],
      ]} />
      <Disclosure title="Identification reasoning" count={ident.reasoning.length} open={ident.status !== "IDENTIFIED"}><List items={ident.reasoning} /></Disclosure>
      <Disclosure title="Identification assumptions" count={ident.assumptions.length}><List items={ident.assumptions} /></Disclosure>
    </div>
  );
}

function CounterfactualForm({ estimateId }: { estimateId: string }) {
  const [row, setRow] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<Counterfactual | null>(null);
  const [error, setError] = useState("");
  return <Disclosure title="Observed-row counterfactual">
    <form className="stack" onSubmit={async (event) => {
      event.preventDefault();
      setPending(true);
      setResult(null);
      setError("");
      try {
        setResult(await api.fitCounterfactual(estimateId, Number(row), confirmed));
      } catch (error) {
        setError(error instanceof Error ? error.message : String(error));
      } finally {
        setPending(false);
      }
    }}>
      <label className="field">Reference row (zero-based)<input type="number" min="0" step="1" required value={row} onChange={(event) => setRow(event.target.value)} /></label>
      <p className="muted" style={{ margin: 0 }}>The treatment observed in this row must equal the registered contrast’s baseline.</p>
      <label className="check"><input type="checkbox" checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)} /> <span>I confirm independent rows within one regime, valid pre-treatment adjustment inputs, and an invariant additive disturbance for the reference unit.</span></label>
      <div><button className="btn primary" type="submit" disabled={pending || !confirmed}>{pending ? "Fitting…" : "Fit counterfactual"}</button></div>
      {error && <div className="error" role="alert">{error}</div>}
      {result && <div aria-live="polite" className="stack">
        <strong>{result.evidence_class.replaceAll("_", " ")}{result.synthetic ? " · synthetic data" : ""}</strong>
        <p className="muted">This scenario predicts an outcome for one row under the stated structural assumptions. The population effect appears in the separate estimate above.</p>
        <small>Saved scenario {result.counterfactual_id}</small>
        <KV rows={[["Reference row (zero-based)", result.reference_row],
          ["Treatment contrast", `${result.treatment} from ${fmt(result.baseline_value)} to ${fmt(result.target_value)}`],
          ["Adjustment variables", result.adjustment_set.join(", ") || "Empty adjustment set"]]} />
        {result.abstention_reason ?? <>
          <div>Observed {result.outcome} {fmt(result.reference_outcome)} · Modelled {result.outcome} {fmt(result.predicted_outcome)}</div>
          {result.outcome_interval && <div>95% model-conditional interval [{result.outcome_interval.map((value) => fmt(value)).join(", ")}]</div>}
          <div>{result.functional_form?.replaceAll("_", " ")}</div>
        </>}
        <Disclosure title="Structural assumptions and limitations">
          <p>{result.assumptions_confirmed ? "Assumptions confirmed by the requester." : "Assumptions awaiting confirmation."}</p>
          <List items={result.assumptions} />
          <p>{result.noise_handling}</p>
          {result.uncertainty_interpretation && <p>{result.uncertainty_interpretation}</p>}
          {result.limitations && <List items={result.limitations} />}
        </Disclosure>
        <Disclosure title="Fitting data and diagnostics">
          <KV rows={[["Dataset", result.dataset_id], ["Dataset fingerprint", <code>{result.dataset_fingerprint}</code>],
            ["Fitting source", result.fitting_data ? `${result.fitting_data.source.replaceAll("_", " ")} · ${result.fitting_data.row_count} dataset rows` : "Unavailable in this record"],
            ...(result.fitting_data?.window ? [["Parent window", `${result.fitting_data.parent_dataset_id}, rows ${result.fitting_data.window.start}–${result.fitting_data.window.end - 1}`] as [string, string]] : []),
            ["Model version", result.model_version], ["Partial SCM", result.model_id], ["Discovery report", result.report_id],
            ["Identification", result.identification_id], ["Registered contrast", result.estimate_id]]} />
          <List items={result.identification_assumptions} />
          <KV rows={Object.entries(result.diagnostics).map(([key, value]) => [key.replaceAll("_", " "), <code>{JSON.stringify(value)}</code>])} />
        </Disclosure>
      </div>}
    </form>
  </Disclosure>;
}

export function EstimateView({ result, allowCounterfactual = false }: { result: EstimateResult; allowCounterfactual?: boolean }) {
  const e = result.estimate;
  const estimated = e.status === "ESTIMATED" && e.estimated_effect !== null;
  const warned = result.known_caveats.length > 0;
  return (
    <div className="stack" data-testid="estimate-view">
      <div className="row"><StatusBadge status={e.status} />{estimated && warned && <span className="badge warning">! estimated with warnings</span>}<span className="mono">{e.estimator_name}</span></div>
      {e.evidence_class && <div className="muted">{e.evidence_class.replaceAll("_", " ")}</div>}
      {estimated ? (
        <>
          <div>
            <div className="stat-label">Estimated causal contrast · {e.treatment} → {e.outcome}</div>
            <div className="effect-hero" data-testid="effect-value">{fmt(e.estimated_effect)}</div>
            <div className="muted">
              E[{e.outcome} | do({e.treatment} = {fmt(e.target_value)})] − E[{e.outcome} | do({e.treatment} ={" "}
              {e.baseline_value === null ? "observed" : fmt(e.baseline_value)})] · 95% CI{" "}
              <span data-testid="ci">[{fmt(e.ci_lower)}, {fmt(e.ci_upper)}]</span>
              {e.estimated_effect !== null && e.estimated_effect !== 0 && <> · direction: <b>{e.estimated_effect > 0 ? "increases" : "decreases"} {e.outcome}</b></>}
            </div>
          </div>
          {e.ci_lower !== null && e.ci_upper !== null && <EffectInterval effect={e.estimated_effect!} lo={e.ci_lower} hi={e.ci_upper} outcome={e.outcome} />}
          <KV rows={[["Adjustment set", e.adjustment_set.length ? e.adjustment_set.join(", ") : "empty (no adjustment needed under the graph)"],
            ["Change estimated", `${e.treatment}: ${e.baseline_value === null ? "observed" : fmt(e.baseline_value)} → ${fmt(e.target_value)} (the whole contrast, not per unit)`],
            ["Rows used", e.n_rows_used]]} />
          <p className="muted" style={{ margin: 0 }}>The interval reflects sampling uncertainty under the stated assumptions. It does not measure
            whether the causal assumptions hold: identification and estimation are separate steps. It is a model-based estimate, not a guaranteed real-world intervention outcome; units follow the data columns.</p>
        </>
      ) : (
        <Callout tone="abstain" title={`Twinie did not estimate this effect (${e.status.replace(/_/g, " ").toLowerCase()})`}>
          <span data-testid="abstention-reason">{e.reasoning[e.reasoning.length - 1] ?? "No reason given."}</span>
          <span className="muted"> No effect estimate is reported. This is an abstention, not a failure and not a zero effect.</span>
        </Callout>
      )}
      {allowCounterfactual && estimated && e.outcome_type === "continuous" && e.baseline_value !== null && e.ci_lower !== null && e.ci_upper !== null &&
        <CounterfactualForm key={result.estimate_id} estimateId={result.estimate_id} />}
      {result.known_caveats.map((c, i) => <Callout key={i} tone="warning" title="Known limitation for this estimand">{c}</Callout>)}
      <div><h3>Diagnostics</h3>
        <div className="grid cols-3" style={{ gap: 10 }}>
          <Metric label="Bootstrap replicates" value={`${e.bootstrap_success_count}/${e.bootstrap_requested_count}`} sub={e.bootstrap_method} />
          <Metric label="Success rate" value={e.bootstrap_success_rate === null ? "—" : `${(e.bootstrap_success_rate * 100).toFixed(1)}%`} />
          <Metric label="Rows used" value={e.n_rows_used?.toLocaleString?.() ?? e.n_rows_used} sub={`outcome: ${e.outcome_type}`} />
        </div>
      </div>
      <Disclosure title="All diagnostics" count={Object.keys(e.diagnostics).length}>
        <KV rows={[["Target / baseline means", `${fmt(e.estimated_target_mean)} / ${fmt(e.estimated_baseline_mean)}`],
          ...Object.entries(e.diagnostics).map(([k, v]): [string, React.ReactNode] => [k, typeof v === "number" ? fmt(v) : <code>{JSON.stringify(v)}</code>])]} />
      </Disclosure>
      <Disclosure title="Estimation reasoning" count={e.reasoning.length}><List items={e.reasoning} /></Disclosure>
      <div className="grid cols-2">
        <Disclosure title="Assumptions" count={e.assumptions.length}><List items={e.assumptions} /></Disclosure>
        <Disclosure title="Limitations" count={e.limitations.length}><List items={e.limitations} /></Disclosure>
      </div>
    </div>
  );
}

export function ProvenanceView({ dataset, discovery, modelId, identificationId, estimateId }: {
  dataset: DatasetSummary | null; discovery: DiscoveryResult; modelId: string; identificationId?: string; estimateId?: string | null;
}) {
  const c = discovery.config;
  return (
    <Panel title="Data provenance and configuration">
      <ExogeneityBanner active={discovery.setpoint_exogeneity_assumed} />
      <div className="grid cols-2" style={{ marginTop: 12 }}>
        <KV rows={[
          ["Dataset", <code>{discovery.dataset_id}</code>],
          ["Source", dataset ? `${dataset.source}${dataset.synthetic ? " (synthetic simulator data, not real equipment)" : ""}` : "—"],
          ["Window", dataset?.window ? `rows [${dataset.window.start}, ${dataset.window.end}) of ${dataset.parent_dataset_id}` : "whole dataset"],
          ["Fingerprint", <code>{dataset?.dataset_fingerprint.slice(0, 24) ?? "—"}…</code>],
          ["Report", <code>{discovery.report_id}</code>],
          ["Model (PartialSCM)", <code>{modelId}</code>],
          ["Identification", identificationId ? <code>{identificationId}</code> : "—"],
          ["Estimate", estimateId ? <code>{estimateId}</code> : "—"],
        ]} />
        <KV rows={[
          ["Algorithm / CI test", `${c.algorithm} / ${c.ci_test}`],
          ["alpha", c.alpha],
          ["Sample budget", `${c.max_samples} (used ${discovery.report.n_rows_used} of ${discovery.report.n_rows_input})`],
          ["Seed", c.seed],
          ["Min detectable effect", c.ci_test === "fisherz_power" ? c.min_detectable_effect : "n/a"],
          ["Effective sample size", c.ci_test === "fisherz_power" ? String(c.effective_sample_size) : "n/a"],
          ["Setpoint tiers", c.enforce_setpoint_tiers ? "ON (exogeneity assumed)" : "off"],
          ["Direction provenance", (() => {
            const os = discovery.report.edge_orientations ?? [];
            if (!os.length) return "not recorded for this report";
            const n = (k: string) => os.filter((o) => o.orientation_source === k).length;
            return `${n("observational")} learned from data · ${n("background_knowledge")} supplied by background knowledge · ${n("unresolved")} unresolved`;
          })()],
          ["Regime label", discovery.report.regime_label ?? "—"],
        ]} />
      </div>
    </Panel>
  );
}
