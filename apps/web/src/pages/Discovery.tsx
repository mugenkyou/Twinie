import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { DiscoveryRequest, RouteDecision } from "../api/types";
import { edgeClass } from "../components/PagGraph";
import { Button, Callout, Disclosure, Empty, ErrorText, ExogeneityBanner, List, Metric, Panel, StatusBadge, useAction } from "../components/ui";
import { useSession } from "../state";

const CI_BY_ALGORITHM: Record<string, DiscoveryRequest["ci_test"][]> = { fci: ["kci", "fisherz_power"], pc: ["fisherz"] };
const CI_LABEL: Record<string, string> = {
  kci: "KCI: kernel, non-parametric (engine default)",
  fisherz_power: "Power-aware Fisher-Z (Phase 2)",
  fisherz: "Fisher-Z: linear-Gaussian",
};
// Engine defaults (DiscoveryConfig). Nothing is pre-enabled beyond them.
const DEFAULTS = { algorithm: "fci", ci_test: "kci", alpha: 0.05, max_samples: 400, seed: 42, min_detectable_effect: 0.05,
  effective_sample_size: true, enforce_setpoint_tiers: false, acknowledge_setpoint_exogeneity: false } as const;

/** Plain-language statement of what the selected configuration assumes. Descriptive only. */
export function describeAssumptions(c: Omit<DiscoveryRequest, "dataset_id">): string[] {
  const out = ["The window is one homogeneous operating regime (discovery does not split regimes)."];
  out.push(c.algorithm === "fci"
    ? "FCI allows latent confounders: the output is a PAG that keeps orientation uncertainty."
    : "PC assumes causal sufficiency (no unobserved common causes). The factory has a latent cause, so treat PC as a comparison baseline only.");
  if (c.ci_test === "kci") out.push("KCI is non-parametric; binary failure is encoded as 0/1.");
  if (c.ci_test === "fisherz") out.push("Fisher-Z assumes linear-Gaussian relationships; binary failure is excluded.");
  if (c.ci_test === "fisherz_power") {
    out.push(`Power-aware Fisher-Z tests linear partial correlation and accepts independence only when a standardised effect of ${c.min_detectable_effect} was detectable with 80% power; otherwise the edge is kept.`);
    if (c.effective_sample_size) out.push("Effective sample size uses autocorrelation, so rows must be in time order.");
  }
  out.push(`At most ${c.max_samples} rows are used (uniform random subsample, seed ${c.seed}).`);
  if (c.enforce_setpoint_tiers) out.push("ASSUMED: setpoints have no observed or latent causes (exogenous). This is background knowledge, not a finding from the data.");
  return out;
}

export function Discovery() {
  const { s, setDiscovery, go } = useSession();
  const ds = s.dataset;
  const [cfg, setCfg] = useState<Omit<DiscoveryRequest, "dataset_id">>({ ...DEFAULTS });
  const [confirmForRouting, setConfirmForRouting] = useState(false);
  const [route, setRoute] = useState<RouteDecision | null>(null);
  const [acceptedId, setAcceptedId] = useState<string | null>(null);
  const [history, setHistory] = useState<RouteDecision[]>([]);
  const routing = useAction(), run = useAction();
  const loadHistory = () => { if (ds) api.routingHistory(ds.dataset_id).then(setHistory).catch(() => setHistory([])); };
  useEffect(() => {
    // A routing decision belongs to one dataset: never carry it (or its acceptance) over to another.
    setRoute(null); setAcceptedId(null);
    let alive = true;
    if (ds) api.routingHistory(ds.dataset_id).then((h) => { if (alive) setHistory(h); }).catch(() => { if (alive) setHistory([]); });
    else setHistory([]);
    return () => { alive = false; };
  }, [ds?.dataset_id]);
  const hasSetpoints = !!ds && ["machine_load_setpoint", "coolant_setpoint"].every((c) => ds.columns.includes(c));
  const blocked = cfg.enforce_setpoint_tiers && !cfg.acknowledge_setpoint_exogeneity;

  if (!ds) return <Empty title="No dataset selected" action={<Button primary onClick={() => go("telemetry")}>Go to Telemetry</Button>}>Load telemetry first.</Empty>;
  const upd = (patch: Partial<typeof cfg>) => setCfg((c) => ({ ...c, ...patch }));

  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Analysis · 2</div>
          <h1>Discovery</h1>
          <p>Configure causal discovery for <span className="mono">{ds.label}</span> ({ds.row_count.toLocaleString()} rows). Defaults are the engine's conservative defaults.</p>
        </div>
      </div>
      <div className="grid cols-2">
        <Panel title="Configuration">
          <div className="stack">
            <div className="form-grid">
              <label className="field">Algorithm
                <select aria-label="Algorithm" value={cfg.algorithm} onChange={(e) => {
                  const algorithm = e.target.value as DiscoveryRequest["algorithm"];
                  upd({ algorithm, ci_test: CI_BY_ALGORITHM[algorithm][0] });
                }}>
                  <option value="fci">FCI (latent-aware PAG)</option>
                  <option value="pc">PC (baseline, CPDAG)</option>
                </select>
              </label>
              <label className="field">CI test
                <select aria-label="CI test" value={cfg.ci_test} onChange={(e) => upd({ ci_test: e.target.value as DiscoveryRequest["ci_test"] })}>
                  {CI_BY_ALGORITHM[cfg.algorithm].map((t) => <option key={t} value={t}>{CI_LABEL[t]}</option>)}
                </select>
              </label>
              </div>
            <div className="row">
              <Button onClick={() => setCfg({ ...DEFAULTS, ci_test: "fisherz_power", max_samples: Math.min(ds.row_count, 5000), enforce_setpoint_tiers: hasSetpoints })}>
                Use the sample-data preset</Button>
              <span className="muted">FCI + power-aware Fisher-Z + setpoint tiers. You still acknowledge the assumption below.</span>
            </div>
            <Disclosure title="Statistical settings">
              <div className="form-grid">
              <label className="field">alpha<input aria-label="alpha" type="number" step="0.01" value={cfg.alpha} onChange={(e) => upd({ alpha: Number(e.target.value) })} /></label>
              <label className="field">Sample budget (max rows)<input aria-label="Max samples" type="number" value={cfg.max_samples} onChange={(e) => upd({ max_samples: Number(e.target.value) })} /></label>
              <label className="field">Seed<input aria-label="Discovery seed" type="number" value={cfg.seed} onChange={(e) => upd({ seed: Number(e.target.value) })} /></label>
              </div>
              <div className="row" style={{ marginTop: 10 }}><Button onClick={() => upd({ max_samples: ds.row_count })}>Use all {ds.row_count.toLocaleString()} rows</Button></div>
              {cfg.ci_test === "fisherz_power" && (
              <div className="form-grid" style={{ marginTop: 12 }}>
                <label className="field">Min detectable effect (δ)
                  <input aria-label="Min detectable effect" type="number" step="0.01" value={cfg.min_detectable_effect} onChange={(e) => upd({ min_detectable_effect: Number(e.target.value) })} />
                </label>
                <label className="check" style={{ alignSelf: "flex-end" }}>
                  <input type="checkbox" checked={cfg.effective_sample_size} onChange={(e) => upd({ effective_sample_size: e.target.checked })} />
                  <span>Bartlett effective sample size</span>
                </label>
              </div>
              )}
            </Disclosure>
            <label className="check">
              <input type="checkbox" aria-label="Enforce setpoint tiers" disabled={!hasSetpoints} checked={cfg.enforce_setpoint_tiers}
                     onChange={(e) => upd({ enforce_setpoint_tiers: e.target.checked, acknowledge_setpoint_exogeneity: false })} />
              <span>Enforce setpoint tiers (opt-in background knowledge){!hasSetpoints && <span className="muted">: needs both setpoint columns</span>}</span>
            </label>
            {cfg.enforce_setpoint_tiers && (
              <Callout tone="warning" title="This adds an assumption the data cannot check">
                <span>Setpoint tiers declare that setpoints have <b>no observed or latent causes</b>. Phase 2 found that with KCI this
                  produced biased identifications; use it with power-aware Fisher-Z.</span>
                <label className="check" style={{ marginTop: 8 }}>
                  <input type="checkbox" aria-label="Acknowledge setpoint exogeneity" checked={cfg.acknowledge_setpoint_exogeneity}
                         onChange={(e) => upd({ acknowledge_setpoint_exogeneity: e.target.checked })} />
                  <span>I confirm that in this plant nothing (operators, control loops, other variables) sets these setpoints in response to the process.</span>
                </label>
              </Callout>
            )}
            <Disclosure title="What this run assumes" open count={describeAssumptions(cfg).length}>
              <List items={describeAssumptions(cfg)} />
            </Disclosure>
            <div className="row">
              <Button primary busy={run.busy} disabled={blocked}
                      title={blocked ? "Acknowledge the setpoint-exogeneity assumption first" : undefined}
                      onClick={() => run.run(async () => {
                        if (!Number.isFinite(cfg.alpha) || cfg.alpha <= 0 || cfg.alpha >= 1) throw new Error("alpha must be between 0 and 1.");
                        if (!Number.isInteger(cfg.max_samples) || cfg.max_samples < 1) throw new Error("Sample budget must be a whole number ≥ 1.");
                        if (!Number.isInteger(cfg.seed) || cfg.seed < 0) throw new Error("Seed must be a whole number ≥ 0.");
                        if (cfg.ci_test === "fisherz_power" && (!Number.isFinite(cfg.min_detectable_effect) || cfg.min_detectable_effect <= 0 || cfg.min_detectable_effect >= 1))
                          throw new Error("Min detectable effect (δ) must be between 0 and 1.");
                        const d = await api.discover({ dataset_id: ds.dataset_id, ...cfg, routing_decision_id: acceptedId });
                        loadHistory();
                        const m = await api.buildModel(d.dataset_id, d.report_id);
                        setDiscovery(d, m);
                      })}>Run causal discovery</Button>
              {run.busy && <span className="muted" role="status">Running the engine… KCI on large samples can take minutes.</span>}
            </div>
            <ErrorText error={run.error} />
          </div>
        </Panel>

        <div className="stack">
          <Panel title="Analysis routing" actions={<Button busy={routing.busy} onClick={() => routing.run(async () => {
            setRoute(await api.route(ds.dataset_id, confirmForRouting)); setAcceptedId(null); loadHistory();
          })}>Get recommendation</Button>}>
            <p className="muted">Adaptive, rule-based recommendation from this dataset's quality, regime checks, size, the assumptions
              you confirm, the evaluation evidence that applies to it and earlier routing outcomes. Causal memory is shown as context only.
              It runs nothing and never enables an assumption for you.</p>
            <label className="check">
              <input type="checkbox" aria-label="Setpoints exogenous for routing" checked={confirmForRouting} onChange={(e) => setConfirmForRouting(e.target.checked)} />
              <span>I can vouch that setpoints are exogenous in this plant</span>
            </label>
            <ErrorText error={routing.error} />
            {route && (
              <div className="stack" data-testid="route-decision" style={{ marginTop: 10 }}>
                <div className="row"><span className="badge neutral">{route.router} · adaptive: {String(route.adaptive)}</span>
                  <StatusBadge status={route.status} />
                  {route.selected && <span className="mono">{route.selected.algorithm}/{route.selected.ci_test}{route.selected.enforce_setpoint_tiers ? " + tiers" : ""}</span>}</div>
                {route.selected && (route.sufficiently_supported
                  ? <Callout tone="info" title="Sufficiently supported">Documented evaluation evidence applies to this dataset and its regime is verified.</Callout>
                  : <Callout tone="warning" title="Not sufficiently supported">{route.support_reasons.join("; ")}. Treat this as the conservative fallback.</Callout>)}
                {route.missing_inputs.length > 0 && <Callout tone="warning" title="Missing inputs"><List items={route.missing_inputs} /></Callout>}
                {route.assumptions_to_confirm.length > 0 && <Callout tone="info" title="Assumptions only you can confirm"><List items={route.assumptions_to_confirm} /></Callout>}
                <Disclosure title="Why it was recommended" open><List items={route.rationale} /></Disclosure>
                {route.warnings.length > 0 && <Callout tone="warning" title="Warnings"><List items={route.warnings} /></Callout>}
                {route.candidates.length > 0 && <Disclosure title="Alternatives considered and rejected" count={route.candidates.length}>
                  <div className="scroll-x"><table data-testid="route-candidates">
                    <thead><tr><th>Rank</th><th>Configuration</th><th>Status</th><th>Reasons</th></tr></thead>
                    <tbody>{[...route.candidates].sort((a, b) => (a.rank ?? 99) - (b.rank ?? 99)).map((c) => (
                      <tr key={c.key}><td>{c.rank ?? "—"}</td><td className="mono">{c.label}</td>
                        <td>{c.eligible ? "eligible" : "rejected"}{c.evidence_applies ? " · evidence applies" : ""}</td>
                        <td>{c.reasons.join(" ") || "Selected."}</td></tr>
                    ))}</tbody>
                  </table></div>
                  <p className="muted">{route.score_note}</p></Disclosure>}
                {route.assumptions.length > 0 && <Disclosure title="Assumptions required" count={route.assumptions.length}><List items={route.assumptions} /></Disclosure>}
                <Disclosure title="Causal memory (context only)"><div>
                  {route.memory.error ? <p className="muted">Unavailable: {route.memory.error}</p>
                    : route.memory.claims.length === 0 ? <p className="muted">No earlier findings on these variables.</p>
                    : <List items={route.memory.claims.map((c) => `${c.treatment} → ${c.outcome}: ${c.status}, ${c.evidence} evidence record(s), configurations used: ${c.configurations_used.join(", ")}`)} />}</div></Disclosure>
                <Disclosure title="Known limitations" count={route.limitations.length}><List items={route.limitations} /></Disclosure>
                <Disclosure title="Evidence reference"><p className="muted" style={{ margin: 0 }}>Evidence: <code>{route.evidence}</code> · decision <code>{route.decision_id}</code></p></Disclosure>
                {route.status === "recommended" && route.selected && (
                  <Button onClick={() => routing.run(async () => {
                    const accepted = await api.acceptRoute(route.decision_id, confirmForRouting);
                    const r = accepted.selected!;
                    setRoute(accepted); setAcceptedId(accepted.decision_id); loadHistory();
                    setCfg({ algorithm: r.algorithm, ci_test: r.ci_test, alpha: r.alpha, max_samples: r.max_samples, seed: r.seed,
                      min_detectable_effect: r.min_detectable_effect, effective_sample_size: r.effective_sample_size,
                      enforce_setpoint_tiers: r.enforce_setpoint_tiers, acknowledge_setpoint_exogeneity: false });
                  })} disabled={acceptedId === route.decision_id}>
                    {acceptedId === route.decision_id ? "Accepted and applied to form" : "Accept and apply to form (you still acknowledge assumptions)"}</Button>
                )}
              </div>
            )}
          </Panel>

          {history.length > 0 && (
            <Panel title="Routing decision history" className="">
              <div className="scroll-x"><table data-testid="routing-history">
                <thead><tr><th>When</th><th>Status</th><th>Selected</th><th>Supported</th><th>Accepted</th><th>Discovery outcomes</th></tr></thead>
                <tbody>{history.map((h) => (
                  <tr key={h.decision_id}><td className="muted">{new Date(h.created_at).toLocaleString()}</td>
                    <td><StatusBadge status={h.status} /></td><td className="mono">{h.selected_candidate ?? "—"}</td>
                    <td>{h.selected ? (h.sufficiently_supported ? "yes" : "no") : "—"}</td><td>{h.accepted ? "yes" : "no"}</td>
                    <td className="mono">{h.outcomes.map((o) => `${o.discovery_status}${o.followed ? "" : " (config changed)"}`).join(", ") || "—"}</td></tr>
                ))}</tbody>
              </table></div>
            </Panel>
          )}

          {s.discovery && (() => {
            const rep = s.discovery.report;
            const c = rep.edges.reduce<Record<string, number>>((m, e) => ({ ...m, [edgeClass(e)]: (m[edgeClass(e)] ?? 0) + 1 }), {});
            return (
              <Panel title="Discovery result" actions={<Button primary onClick={() => go("graph")}>View graph →</Button>}>
                <div className="stack">
                  <ExogeneityBanner active={s.discovery.setpoint_exogeneity_assumed} />
                  <div className="row"><StatusBadge status={rep.status} /><span className="mono">{rep.n_rows_used} rows used · {s.discovery.report_id}</span></div>
                  <div className="grid cols-2" style={{ gap: 10 }}>
                    <Metric label="Variables" value={rep.variables.length} />
                    <Metric label="Edges" value={rep.edges.length} />
                    <Metric label="Directed" value={c.definite ?? 0} sub="definite" />
                    <Metric label="Uncertain" value={(c.uncertain ?? 0) + (c.bidirected ?? 0) + (c.undirected ?? 0)} sub="not directed claims" />
                  </div>
                  {rep.reason && <p className="error">{rep.reason}</p>}
                  <p className="muted" style={{ margin: 0 }}>A completed run does not mean every edge is true: edges are claims under the stated assumptions.</p>
                </div>
              </Panel>
            );
          })()}
        </div>
      </div>
    </>
  );
}
