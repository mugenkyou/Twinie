import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { Experiment, ExecutionSummary, OperationalMetrics } from "../api/types";
import { InvestigationPipeline } from "../components/InvestigationPipeline";
import { Button, Callout, Disclosure, ErrorText, List, Panel, useAction } from "../components/ui";

type Mode = "exact" | "reexecute" | "compare";
const MODE_HELP: Record<Mode, string> = {
  exact: "Read a saved run back and re-verify its integrity. Nothing is recomputed.",
  reexecute: "Recompute the saved question with the saved accepted configuration on the same data (fingerprints must match) and report what reproduced.",
  compare: "Put two saved runs side by side. Ground-truth scores appear only for simulator-generated data.",
};
const pct = (v: unknown) => (typeof v === "number" ? v.toFixed(3) : "—");
const dur = (v?: number) => (v == null ? "—" : v < 1000 ? `${v.toFixed(0)} ms` : `${(v / 1000).toFixed(2)} s`);

export function Experiments() {
  const [runs, setRuns] = useState<ExecutionSummary[]>([]);
  const [past, setPast] = useState<Experiment[]>([]);
  const [metrics, setMetrics] = useState<OperationalMetrics | null>(null);
  const [mode, setMode] = useState<Mode>("exact");
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const [res, setRes] = useState<Record<string, any> | null>(null);
  const act = useAction();
  const refresh = () => Promise.all([api.executions().then(setRuns), api.experiments().then(setPast), api.operationalMetrics().then(setMetrics)]).catch(() => undefined);
  useEffect(() => { void refresh(); }, []);
  const finished = runs.filter((r) => r.overall_status !== "RUNNING");
  const ready = a && (mode !== "compare" || (b && b !== a));
  const go = () => act.run(async () => { setRes(await api.runExperiment({ mode, run_id: a, other_run_id: mode === "compare" ? b : undefined })); void refresh(); });
  const label = (r: ExecutionSummary) => `${r.run_id} · ${r.treatment} → ${r.outcome} · ${r.overall_status.toLowerCase()} · ${r.started_at.slice(0, 16).replace("T", " ")}`;

  return (
    <div className="stack">
      <div className="page-head" style={{ marginBottom: 4 }}><div>
        <div className="eyebrow">Records</div>
        <h1>Replay laboratory</h1>
        <p>Replay, re-execute and compare saved investigations. Every number here is read from a saved record or recomputed by the real pipeline; nothing is simulated.</p>
      </div></div>

      <Panel title="Operational metrics">
        {!metrics || metrics.runs === 0 ? <p className="muted" data-testid="no-metrics">No recorded runs yet. Metrics appear after the first investigation.</p> : (
          <div className="stack" data-testid="metrics">
            <p>{metrics.runs} recorded run(s): {Object.entries(metrics.by_status).map(([k, v]) => `${v} ${k.toLowerCase().replace("_", " ")}`).join(", ")}. Discovery cache hits: {metrics.discovery_cache_hits}.</p>
            <div className="table-wrap" style={{ maxHeight: "none" }}><table>
              <thead><tr><th>Stage</th><th>Runs timed</th><th>Min</th><th>Mean</th><th>Max</th><th>p50</th><th>p95</th></tr></thead>
              <tbody>{[["whole run", metrics.run_duration_ms] as const, ...Object.entries(metrics.stage_duration_ms)].map(([k, s]) => (
                <tr key={k}><td>{k}</td><td>{s.n}</td><td>{dur(s.min)}</td><td>{dur(s.mean)}</td><td>{dur(s.max)}</td>
                  <td>{s.p50 != null ? dur(s.p50) : "—"}</td><td>{s.p95 != null ? dur(s.p95) : "—"}</td></tr>))}</tbody>
            </table></div>
            <p className="muted">Percentiles are shown only with at least {metrics.min_samples_for_percentiles} timed runs; below that they would describe one or two runs, not a distribution. {metrics.note}</p>
          </div>
        )}
      </Panel>

      <Panel title="New experiment">
        <div className="stack">
          <div className="row" role="radiogroup" aria-label="Experiment type">
            {(["exact", "reexecute", "compare"] as Mode[]).map((m) => (
              <label key={m} className="row"><input type="radio" name="mode" checked={mode === m} onChange={() => { setMode(m); setRes(null); }} />
                {m === "exact" ? "Exact replay" : m === "reexecute" ? "Re-execute" : "Compare two runs"}</label>))}
          </div>
          <p className="muted">{MODE_HELP[mode]}</p>
          {finished.length === 0 ? <Callout tone="info" title="No saved runs">Run an investigation first.</Callout> : (
            <div className="grid cols-2">
              <label className="field">{mode === "compare" ? "Run A" : "Run"}
                <select aria-label="Run A" value={a} onChange={(e) => setA(e.target.value)}><option value="">Select…</option>{finished.map((r) => <option key={r.run_id} value={r.run_id}>{label(r)}</option>)}</select></label>
              {mode === "compare" && <label className="field">Run B
                <select aria-label="Run B" value={b} onChange={(e) => setB(e.target.value)}><option value="">Select…</option>{finished.map((r) => <option key={r.run_id} value={r.run_id}>{label(r)}</option>)}</select></label>}
            </div>)}
          <div className="row"><Button primary busy={act.busy} disabled={!ready} onClick={go}>{mode === "reexecute" ? "Re-execute (runs discovery again)" : "Run experiment"}</Button></div>
          <ErrorText error={act.error} />
        </div>
      </Panel>

      {res && <Result r={res} />}

      <Panel title="Earlier experiments">
        {past.length === 0 ? <p className="muted">None yet.</p> : (
          <div className="table-wrap"><table><thead><tr><th>When</th><th>Type</th><th>Run</th><th>Other run</th><th /></tr></thead>
            <tbody>{past.map((e) => (<tr key={e.experiment_id}><td>{e.created_at.slice(0, 19).replace("T", " ")}</td><td>{e.mode}</td>
              <td className="mono">{e.run_id}</td><td className="mono">{e.other_run_id ?? "—"}</td>
              <td><Button onClick={() => act.run(async () => { const x = await api.experiment(e.experiment_id); setRes({ ...x.result, mode: e.mode, experiment_id: e.experiment_id }); })}>Open</Button></td></tr>))}</tbody></table></div>)}
      </Panel>
    </div>
  );
}

function Diff({ d }: { d: { only_original?: string[]; only_new?: string[]; only_a?: string[]; only_b?: string[]; changed: string[] | Record<string, [string, string]> } }) {
  const a = d.only_original ?? d.only_a ?? [], b = d.only_new ?? d.only_b ?? [];
  const ch = Array.isArray(d.changed) ? d.changed : Object.entries(d.changed).map(([k, v]) => `${k}: ${v[0]} → ${v[1]}`);
  if (!a.length && !b.length && !ch.length) return <p>No edge differences.</p>;
  return <List items={[...a.map((x) => `only in first: ${x}`), ...b.map((x) => `only in second: ${x}`), ...ch.map((x) => `changed: ${x}`)]} />;
}

function Result({ r }: { r: Record<string, any> }) {
  if (r.mode === "exact") return (
    <Panel title="Exact replay">
      <div className="stack" data-testid="result-exact">
        <p>Run <span className="mono">{r.run_id}</span> · stored integrity: <b>{r.integrity ?? "unknown"}</b> · {r.status}</p>
        <p className="muted">{r.note}</p>
        {r.execution && <InvestigationPipeline rec={r.execution} mode="replay" title="Recorded execution" />}
      </div>
    </Panel>);
  if (r.mode === "reexecute") return (
    <Panel title="Re-execution">
      <div className="stack" data-testid="result-reexecute">
        <Callout tone={r.reproduced ? "info" : "warning"} title={r.reproduced ? "Reproduced: every check matched" : "Not fully reproduced: see the checks below"}>
          New run <span className="mono">{r.new_run_id}</span>. Discovery was {r.discovery_recomputed ? "recomputed" : "served from cache (not recomputed)"}.
        </Callout>
        <div className="table-wrap"><table><thead><tr><th>Check</th><th>Result</th></tr></thead>
          <tbody>{Object.entries(r.checks as Record<string, boolean>).map(([k, v]) => <tr key={k}><td>{k.replace(/_/g, " ")}</td><td>{v ? "✓ matches" : "✕ differs"}</td></tr>)}</tbody></table></div>
        <Disclosure title="Edge differences" open><Diff d={r.edge_differences} /></Disclosure>
        <p className="muted">Duration: original {dur(r.durations_ms.original)}, new {dur(r.durations_ms.new)}. {r.note}</p>
      </div>
    </Panel>);
  const gt = (s: any) => s.ground_truth;
  return (
    <Panel title="Comparison">
      <div className="stack" data-testid="result-compare">
        {r.warnings.length > 0 && <Callout tone="warning" title="Comparability"><List items={r.warnings} /></Callout>}
        <div className="table-wrap"><table>
          <thead><tr><th /><th>Run A <span className="mono">{r.a.run_id}</span></th><th>Run B <span className="mono">{r.b.run_id}</span></th></tr></thead>
          <tbody>
            <tr><td>Status</td><td>{r.a.status}</td><td>{r.b.status}</td></tr>
            <tr><td>Configuration fingerprint</td><td className="mono">{r.a.configuration_fingerprint?.slice(0, 12) ?? "—"}</td><td className="mono">{r.b.configuration_fingerprint?.slice(0, 12) ?? "—"}</td></tr>
            <tr><td>Dataset fingerprint</td><td className="mono">{r.a.dataset_fingerprint?.slice(0, 12) ?? "—"}</td><td className="mono">{r.b.dataset_fingerprint?.slice(0, 12) ?? "—"}</td></tr>
            <tr><td>Edges</td><td>{r.a.edge_count}</td><td>{r.b.edge_count}</td></tr>
            <tr><td>Estimated effect</td><td>{pct(r.a.estimate?.estimated_effect)}</td><td>{pct(r.b.estimate?.estimated_effect)}</td></tr>
            <tr><td>Duration</td><td>{dur(r.a.duration_ms)}</td><td>{dur(r.b.duration_ms)}</td></tr>
            {gt(r.a) || gt(r.b) ? <>
              <tr><td>Skeleton precision / recall (vs known truth)</td><td>{gt(r.a) ? `${pct(gt(r.a).skeleton_precision)} / ${pct(gt(r.a).skeleton_recall)}` : "—"}</td><td>{gt(r.b) ? `${pct(gt(r.b).skeleton_precision)} / ${pct(gt(r.b).skeleton_recall)}` : "—"}</td></tr>
              <tr><td>False definite ancestral claims</td><td>{gt(r.a)?.false_definite_ancestral_claims ?? "—"} of {gt(r.a)?.definite_ancestral_claims ?? "—"}</td><td>{gt(r.b)?.false_definite_ancestral_claims ?? "—"} of {gt(r.b)?.definite_ancestral_claims ?? "—"}</td></tr></> : null}
          </tbody></table></div>
        <p className="muted" data-testid="gt-note">{r.ground_truth_note}</p>
        <Disclosure title="Configuration differences" open>{Object.keys(r.configuration_differences).length === 0 ? <p>The accepted configurations are identical.</p>
          : <List items={Object.entries(r.configuration_differences as Record<string, [unknown, unknown]>).map(([k, v]) => `${k}: ${String(v[0])} → ${String(v[1])}`)} />}</Disclosure>
        <Disclosure title="Edge differences" open><Diff d={r.edge_differences} /></Disclosure>
      </div>
    </Panel>);
}
