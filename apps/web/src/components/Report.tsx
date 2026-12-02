import { useState } from "react";
import type { DatasetSummary, DiscoveryResult, EstimateResult, Identification } from "../api/types";
import { Callout, ExogeneityBanner, KV, List, Panel, StatusBadge, fmt } from "./ui";

/** Point + interval against a zero reference. Positions backend values only; computes no statistic. */
export function EffectInterval({ effect, lo, hi }: { effect: number; lo: number; hi: number }) {
  const [hover, setHover] = useState(false);
  const min = Math.min(lo, 0), max = Math.max(hi, 0);
  const pad = (max - min || Math.abs(effect) || 1) * 0.15;
  const a = min - pad, b = max + pad;
  const W = 520, x = (v: number) => 20 + ((v - a) / (b - a)) * (W - 40);
  const ticks = Array.from({ length: 5 }, (_, i) => a + ((b - a) * i) / 4);
  return (
    <div className="graph-wrap" style={{ maxWidth: 560 }}>
      <svg viewBox={`0 0 ${W} 86`} role="img" data-testid="effect-interval"
           aria-label={`Estimated effect ${fmt(effect)}, 95% interval ${fmt(lo)} to ${fmt(hi)}`}>
        <line x1={20} x2={W - 20} y1={58} y2={58} stroke="var(--border)" />
        {ticks.map((t, i) => (
          <g key={i}>
            <line x1={x(t)} x2={x(t)} y1={58} y2={62} stroke="var(--text-secondary)" />
            <text x={x(t)} y={76} textAnchor="middle" fontSize={10.5} fill="var(--text-secondary)">{fmt(t, 3)}</text>
          </g>
        ))}
        <line x1={x(0)} x2={x(0)} y1={8} y2={58} stroke="var(--text-secondary)" strokeDasharray="3 3" />
        <text x={x(0) + 4} y={16} fontSize={10.5} fill="var(--text-secondary)">no effect</text>
        <g onMouseEnter={() => setHover(true)} onMouseLeave={() => setHover(false)}>
          <rect x={x(lo) - 2} y={22} width={Math.max(4, x(hi) - x(lo) + 4)} height={24} fill="transparent" />
          <line x1={x(lo)} x2={x(hi)} y1={34} y2={34} stroke="var(--accent)" strokeWidth={3} strokeLinecap="round" />
          <line x1={x(lo)} x2={x(lo)} y1={27} y2={41} stroke="var(--accent)" strokeWidth={2} />
          <line x1={x(hi)} x2={x(hi)} y1={27} y2={41} stroke="var(--accent)" strokeWidth={2} />
          <circle cx={x(effect)} cy={34} r={6} fill="var(--accent-strong)" stroke="var(--surface-1)" strokeWidth={2} />
        </g>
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
      <div><h3>Identification reasoning</h3><List items={ident.reasoning} /></div>
      <div><h3>Identification assumptions</h3><List items={ident.assumptions} /></div>
    </div>
  );
}

export function EstimateView({ result }: { result: EstimateResult }) {
  const e = result.estimate;
  const estimated = e.status === "ESTIMATED" && e.estimated_effect !== null;
  return (
    <div className="stack" data-testid="estimate-view">
      <div className="row"><StatusBadge status={e.status} /><span className="mono">{e.estimator_name}</span></div>
      {estimated ? (
        <>
          <div>
            <div className="stat-label">Estimated causal contrast</div>
            <div className="effect-hero" data-testid="effect-value">{fmt(e.estimated_effect)}</div>
            <div className="muted">
              E[{e.outcome} | do({e.treatment} = {fmt(e.target_value)})] − E[{e.outcome} | do({e.treatment} ={" "}
              {e.baseline_value === null ? "observed" : fmt(e.baseline_value)})] · 95% CI{" "}
              <span data-testid="ci">[{fmt(e.ci_lower)}, {fmt(e.ci_upper)}]</span>
            </div>
          </div>
          {e.ci_lower !== null && e.ci_upper !== null && <EffectInterval effect={e.estimated_effect!} lo={e.ci_lower} hi={e.ci_upper} />}
          <p className="muted">The interval reflects sampling uncertainty under the stated assumptions. It does not measure
            whether the causal assumptions hold: identification and estimation are separate steps.</p>
        </>
      ) : (
        <Callout tone="warning" title={`Abstained: ${e.status.replace(/_/g, " ")}`}>
          <span data-testid="abstention-reason">{e.reasoning[e.reasoning.length - 1] ?? "No reason given."}</span>
          <span className="muted"> No effect estimate is reported.</span>
        </Callout>
      )}
      {result.known_caveats.map((c, i) => <Callout key={i} tone="warning" title="Known limitation for this estimand">{c}</Callout>)}
      <div className="grid cols-2">
        <div>
          <h3>Bootstrap</h3>
          <KV rows={[
            ["Method", e.bootstrap_method],
            ["Replicates", `${e.bootstrap_success_count} of ${e.bootstrap_requested_count} succeeded`],
            ["Success rate", e.bootstrap_success_rate === null ? "—" : `${(e.bootstrap_success_rate * 100).toFixed(1)}%`],
            ["Rows used", e.n_rows_used],
            ["Outcome type", e.outcome_type],
            ["Target / baseline means", `${fmt(e.estimated_target_mean)} / ${fmt(e.estimated_baseline_mean)}`],
          ]} />
        </div>
        <div>
          <h3>Diagnostics</h3>
          <KV rows={Object.entries(e.diagnostics).map(([k, v]) => [k, typeof v === "number" ? fmt(v) : <code>{JSON.stringify(v)}</code>])} />
        </div>
      </div>
      <div><h3>Estimation reasoning</h3><List items={e.reasoning} /></div>
      <div className="grid cols-2">
        <div><h3>Assumptions</h3><List items={e.assumptions} /></div>
        <div><h3>Limitations</h3><List items={e.limitations} /></div>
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
          ["Regime label", discovery.report.regime_label ?? "—"],
        ]} />
      </div>
    </Panel>
  );
}
