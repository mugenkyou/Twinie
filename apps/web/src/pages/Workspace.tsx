// Overview, Hypothesis Analysis and Drift: read-only views over what the engine returned for the current dataset.
import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { DatasetPreview, Health } from "../api/types";
import { DistributionCompare, TimeSeries } from "../components/charts";
import { edgeClass } from "../components/PagGraph";
import { EstimateView, IdentificationView } from "../components/Report";
import { Button, Callout, Empty, KV, Metric, Panel, StatusBadge, fmt } from "../components/ui";
import { useSession } from "../state";

/** The setup record, only while it still describes the selected dataset: never mix lineages. */
function usePrep() {
  const { s } = useSession();
  return s.prep && s.prep.datasetId === s.dataset?.dataset_id ? s.prep : null;
}

/** Sampled series of the full uploaded file (so both windows are visible). */
function useSeries(id: string | undefined) {
  const [data, setData] = useState<DatasetPreview | null>(null);
  useEffect(() => {
    let alive = true;
    setData(null);
    if (id) api.preview(id, 1, 600).then((p) => { if (alive) setData(p); }).catch(() => undefined);
    return () => { alive = false; };
  }, [id]);
  return data?.dataset_id === id ? data : null;
}

const mean = (p: DatasetPreview, col: string, w: { start: number; end: number }) => {
  const v = (p.series[col] ?? []).filter((x, i): x is number => x !== null && i * p.series_stride >= w.start && i * p.series_stride < w.end);
  return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null;
};

const NeedSetup = () => {
  const { go } = useSession();
  return <Empty title="No investigation yet" action={<Button primary onClick={() => go("configure")}>Investigation Setup</Button>}>Upload a CSV and prepare an investigation first.</Empty>;
};

export function InvestigationOverview() {
  const { s, go } = useSession();
  const prep = usePrep();
  const series = useSeries(prep?.parentId ?? s.dataset?.dataset_id);
  const [picked, setPicked] = useState("");
  if (!s.dataset) return <NeedSetup />;
  const column = picked || prep?.outcome || s.dataset.columns[0];
  const base = prep && series ? mean(series, column, prep.baseline) : null;
  const incident = prep?.incident && series ? mean(series, column, prep.incident) : null;
  const est = s.estimate?.estimate;
  const windows = prep ? [{ label: "baseline", ...prep.baseline, color: "#6b6f66" },
    ...(prep.incident ? [{ label: "incident", ...prep.incident, color: "#b5620a" }] : [])] : undefined;
  return (
    <div className="stack">
      <div className="page-head">
        <div><div className="eyebrow">Workspace</div><h1>{prep ? `Investigating ${prep.outcome}` : "Overview"}</h1>
          <p>{s.dataset.label ?? s.dataset.dataset_id}</p></div>
        {!prep && <Button primary onClick={() => go("configure")}>Investigation Setup</Button>}
      </div>
      <div className="grid cols-4">
        <Panel title="Observations"><Metric label="rows analysed" value={s.dataset.row_count.toLocaleString()} /></Panel>
        <Panel title={`${column} · baseline`}><Metric label="mean of sampled rows" value={base === null ? "—" : fmt(base, 2)} /></Panel>
        <Panel title={`${column} · incident`}><Metric label={base !== null && incident !== null ? `change ${incident >= base ? "+" : ""}${fmt(incident - base, 2)}` : "no incident window"} value={incident === null ? "—" : fmt(incident, 2)} /></Panel>
        <Panel title="Estimated effect">
          <Metric label={est ? `${est.treatment}: ${fmt(est.baseline_value, 2)} → ${fmt(est.target_value, 2)}` : "no estimate"}
                  value={est?.status === "ESTIMATED" ? fmt(est.estimated_effect, 3) : est ? "Abstained" : "—"} />
        </Panel>
      </div>
      <Panel title="Telemetry" actions={
        <select aria-label="Signal" value={column} onChange={(e) => setPicked(e.target.value)}>{s.dataset.columns.map((c) => <option key={c}>{c}</option>)}</select>}>
        {series?.series[column] ? <TimeSeries name={column} values={series.series[column]} stride={series.series_stride} windows={windows} />
          : <p className="muted">Loading signal…</p>}
      </Panel>
      {s.discovery && <Panel title="Causal graph" actions={<Button primary onClick={() => go("graph")}>Open →</Button>}>
        <p>{s.discovery.report.edges.length} edges, {s.discovery.report.edges.filter((e) => edgeClass(e) === "definite").length} with a definite direction.</p>
      </Panel>}
    </div>
  );
}

export function Hypotheses() {
  const { s, go } = useSession();
  const prep = usePrep();
  if (!s.discovery || !prep) return <NeedSetup />;
  const out = prep.outcome;
  // Neighbours of the outcome that the graph does not place downstream of it.
  const candidates = s.discovery.report.edges.flatMap((e) => {
    if (e.source !== out && e.target !== out) return [];
    const atOutcome = e.source === out ? e.source_endpoint : e.target_endpoint;
    const atOther = e.source === out ? e.target_endpoint : e.source_endpoint;
    if (atOutcome === "TAIL" && atOther === "ARROW") return [];
    return [{ name: e.source === out ? e.target : e.source, edge: e }];
  });
  return (
    <div className="stack">
      <div className="page-head"><div><div className="eyebrow">Causal Investigation</div><h1>Hypothesis Analysis</h1>
        <p>Variables the discovered graph links to <code>{out}</code>. They are candidates to examine, not ranked or proven causes.</p></div></div>
      {candidates.length === 0 && <Callout title="No candidates">The graph links no possible cause to {out}.</Callout>}
      <div className="grid cols-2">
        {candidates.map(({ name, edge }) => {
          const drift = prep.regime?.report.distribution_changes.find((c) => c.variable === name);
          const relation = prep.regime?.report.relationship_changes.find((r) => r.variables.includes(name) && r.variables.includes(out));
          return (
            <div key={name} className="hyp-card">
              <div className="row" style={{ justifyContent: "space-between" }}><h2>{name}</h2><StatusBadge status={edgeClass(edge)} /></div>
              <KV rows={[
                ["Graph edge", <code key="e">{edge.notation}</code>],
                ["Distribution drift", !prep.regime ? "no incident window compared" : drift ? `${drift.severity} (${drift.shift_types.join(", ")})` : "none detected"],
                ["Correlation with outcome", relation ? `${fmt(relation.reference_correlation, 2)} → ${fmt(relation.current_correlation, 2)}` : "no change reported"],
              ]} />
            </div>
          );
        })}
      </div>
      {s.identification && <Panel title="Your treatment question"><IdentificationView ident={s.identification.identification} /></Panel>}
      {s.estimate && <EstimateView result={s.estimate} />}
      <div className="row"><Button onClick={() => go("intervention")}>Test another intervention →</Button></div>
    </div>
  );
}

export function Drift() {
  const prep = usePrep();
  const series = useSeries(prep?.parentId);
  if (!prep?.regime || !prep.incident) return <Callout title="No drift comparison">Tick “Compare an incident window” in Investigation Setup to compare two operating windows.</Callout>;
  const r = prep.regime.report;
  return (
    <div className="stack">
      <Panel title="Regime comparison" actions={<StatusBadge status={r.status} />}>
        <p>Baseline rows [{prep.baseline.start}, {prep.baseline.end}) against incident rows [{prep.incident.start}, {prep.incident.end}).</p>
        <KV rows={r.distribution_changes.map((c) => [c.variable, `${c.severity} · ${c.shift_types.join(", ")}`])} />
        {r.relationship_changes.map((c) => <p key={c.variables.join()} className="mono">{c.variables.join(" ↔ ")}: r {fmt(c.reference_correlation, 2)} → {fmt(c.current_correlation, 2)}</p>)}
      </Panel>
      {series && <div className="grid cols-2">
        {r.monitored_columns.map((c) => series.series[c] && (
          <Panel key={c} title={c}><DistributionCompare name={c} values={series.series[c]} stride={series.series_stride} ref={prep.baseline} cur={prep.incident!} /></Panel>
        ))}
      </div>}
    </div>
  );
}

export function EngineStatus() {
  const [health, setHealth] = useState<Health | null>(null);
  const [down, setDown] = useState(false);
  useEffect(() => { api.health().then(setHealth).catch(() => setDown(true)); }, []);
  return (
    <Panel title="Engine">
      {down ? <Callout tone="critical" title="API unreachable">Start the Twinie API and reload.</Callout>
        : <KV rows={Object.entries(health ?? {}).map(([k, v]) => [k, String(v)])} />}
    </Panel>
  );
}
