import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { DatasetPreview, Health, InvestigationSummary } from "../api/types";
import { Sparkline, TimeSeries } from "../components/charts";
import { Button, Callout, Disclosure, Empty, ErrorText, Metric, Panel, StatusBadge, fmt, useAction } from "../components/ui";
import { useSession } from "../state";

const TREND = ["temperature", "machine_load", "coolant_flow", "vibration", "pressure"];

export function Overview({ onOpenInvestigation }: { onOpenInvestigation: (id: string) => void }) {
  const { s, go, addDataset } = useSession();
  const demo = useAction();
  const [health, setHealth] = useState<Health | null>(null);
  const [offline, setOffline] = useState<string | null>(null);
  const [recent, setRecent] = useState<InvestigationSummary[]>([]);
  const [preview, setPreview] = useState<DatasetPreview | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [trend, setTrend] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    api.health().then((h) => { if (alive) setHealth(h); }).catch((e) => { if (alive) setOffline(e.message); });
    api.investigations().then((r) => { if (alive) setRecent(r.slice(0, 6)); }).catch(() => undefined);
    return () => { alive = false; };
  }, []);

  const ds = s.dataset;
  useEffect(() => {
    setPreview(null);
    setPreviewError(null);
    let alive = true;
    if (ds) api.preview(ds.dataset_id, 1, 600)
      .then((p) => { if (alive) setPreview(p); })
      .catch((e) => { if (alive) setPreviewError(e instanceof Error ? e.message : "Failed to load telemetry preview."); });
    return () => { alive = false; };
  }, [ds?.dataset_id]);

  const q = ds ? s.quality[ds.dataset_id] ?? (ds.parent_dataset_id ? s.quality[ds.parent_dataset_id] : undefined) : undefined;
  const regimeKey = ds && (s.regime[ds.dataset_id] ? ds.dataset_id : ds.parent_dataset_id);
  const r = regimeKey ? s.regime[regimeKey] : undefined;
  const numeric = preview ? Object.keys(preview.series) : [];
  const shown = trend ?? TREND.find((c) => numeric.includes(c)) ?? numeric[0];
  const failure = preview?.series["failure"];
  const events = failure ? failure.filter((v) => v === 1).length : null;
  const startDemo = () => demo.run(async () => {
    if (!ds) {
      const response = await fetch("/sample-telemetry.csv");
      if (!response.ok) throw new Error("The sample dataset is unavailable. Load data from Telemetry instead.");
      addDataset(await api.uploadCsv(new File([await response.blob()], "sample-telemetry.csv", { type: "text/csv" })));
    }
    go("investigate");
  });

  const next: [string, string, "telemetry" | "discovery" | "intervention" | "results"] =
    !ds ? ["Load telemetry to begin.", "Load telemetry", "telemetry"]
    : !q ? ["Assess the quality of the active dataset.", "Open Telemetry", "telemetry"]
    : !r ? ["Compare a reference and a current window to check for a regime change.", "Open Telemetry", "telemetry"]
    : !s.discovery ? ["Run causal discovery on a single-regime window.", "Open Discovery", "discovery"]
    : !s.identification ? ["Choose a treatment and outcome and check identification.", "Open Intervention", "intervention"]
    : !s.estimate ? ["Estimate the identified effect, or review why Twinie abstained.", s.identification.identification.status === "IDENTIFIED" ? "Open Intervention" : "Open Results", s.identification.identification.status === "IDENTIFIED" ? "intervention" : "results"]
    : ["Review the result and save the investigation.", "Open Results", "results"];
  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Workspace</div>
          <h1>Factory overview</h1>
          <p>{ds ? <>Working on <span className="mono">{ds.label}</span>{r ? ` · regime ${r.report.status.replace(/_/g, " ").toLowerCase()}` : " · regime not yet compared"}.</> : "Load telemetry to start an analysis. Every value here comes from the Twinie API."}</p>
        </div>
        <Button onClick={() => go("telemetry")}>Explore telemetry</Button>
      </div>
      <section className="demo-hero" aria-labelledby="demo-title">
        <div>
          <div className="eyebrow">Start here · guided demonstration</div>
          <h2 id="demo-title">What happens if we change a factory setpoint?</h2>
          <p>Twinie uses sensor data to investigate whether changing an input could change an outcome. It checks the data, proposes a causal graph, and reports an effect only when the evidence supports one.</p>
          <p className="demo-example"><b>Example:</b> If we change <code>coolant_setpoint</code>, what happens to <code>temperature</code>?</p>
          <div className="row">
            <Button primary busy={demo.busy} onClick={startDemo}>{ds ? "Open investigation" : "Load sample and investigate"}</Button>
            <span className="muted">The sample is synthetic. You confirm assumptions before the analysis runs.</span>
          </div>
          <ErrorText error={demo.error} />
        </div>
        <div className="demo-outcomes" aria-label="Possible outcomes">
          <b>What the judge will see</b>
          <span>1. Why the data can or cannot be used</span>
          <span>2. Which causal links remain uncertain</span>
          <span>3. An estimate with caveats, or a clear reason Twinie abstains</span>
        </div>
      </section>
      <div className="demo-steps" aria-label="Demonstration path">
        <div><b>01 · Ask</b><span>Choose the input and outcome. State the assumptions you know.</span></div>
        <div><b>02 · Investigate</b><span>Review the recommended method, then watch each check run.</span></div>
        <div><b>03 · Explain</b><span>Read the graph, result, uncertainty and saved report.</span></div>
      </div>
      {ds && <div className="callout abstain row" style={{ justifyContent: "space-between", marginBottom: 16 }} data-testid="next-step"><span><b>Detailed workspace:</b> {next[0]}</span><Button onClick={() => go(next[2])}>{next[1]}</Button></div>}
      {offline && <Callout tone="critical" title="API unreachable">{offline}</Callout>}

      <div className="grid cols-4">
        <Metric accent label="Engine" value={<StatusBadge status={health ? "ok" : offline ? "OFFLINE" : null} />} sub={health ? `${health.service} v${health.version}` : "checking…"} />
        <Metric label="Active dataset" value={<span className="mono" style={{ fontSize: 17 }}>{ds?.label ?? "none"}</span>}
                sub={ds ? `${ds.dataset_id}${ds.synthetic ? " · synthetic" : ""}` : "load simulator data or a CSV"} />
        <Metric label="Observations" value={ds ? ds.row_count.toLocaleString() : "—"} sub={ds ? `${ds.columns.length} variables` : undefined} />
        <Metric label="Data quality" value={<StatusBadge status={q?.status} />} sub={q ? `${q.n_issues} issue(s) on ${q.dataset_id}` : "not assessed"} />
      </div>

      <div className="main-side" style={{ marginTop: 16 }}>
        <Panel title="Telemetry" actions={numeric.length > 0 && (<>
          <Button onClick={() => go("telemetry")}>Open in Telemetry</Button>
          <select aria-label="Trend variable" value={shown} onChange={(e) => setTrend(e.target.value)} style={{ minHeight: 32 }}>
            {numeric.map((c) => <option key={c}>{c}</option>)}
          </select></>)}>
          {preview && shown ? (
            <TimeSeries name={shown} values={preview.series[shown]} stride={preview.series_stride} height={250} events={shown !== "failure" ? failure : undefined}
              windows={r && regimeKey === ds?.dataset_id ? [{ label: "reference", ...r.reference_window, color: "#6b6f66" }, { label: "current", ...r.current_window, color: "#b5620a" }] : undefined} />
          ) : previewError ? <ErrorText error={previewError} /> : <Empty title={ds ? "Loading telemetry…" : "No telemetry loaded"}>{ds ? null : "The trend of any variable appears here once data is loaded."}</Empty>}
          {failure && <div className="row" style={{ marginTop: 10 }}>
            <span className="stat-label">Failure flag</span><div style={{ width: 160 }}><Sparkline values={failure} color="var(--critical)" /></div>
            <span className="muted">{events} of {failure.length} sampled rows flagged (every {preview!.series_stride === 1 ? "" : `${preview!.series_stride}th `}row)</span>
          </div>}
        </Panel>

        <div className="stack">
          <Panel title="Regime" actions={r && <Button onClick={() => go("telemetry")}>Compare</Button>}>
            <StatusBadge status={r?.report.status} />
            {r && r.report.distribution_changes.length > 0 && (
              <table style={{ marginTop: 8 }}><thead><tr><th>Variable</th><th>Severity</th><th className="num">Effect</th></tr></thead>
                <tbody>{r.report.distribution_changes.slice(0, 4).map((c) => <tr key={c.variable}><td className="mono">{c.variable}</td><td>{c.severity}</td><td className="num">{fmt(c.effect_size, 2)}</td></tr>)}</tbody></table>)}
            <p className="muted" style={{ marginBottom: 0 }}>
              {r ? `Rows [${r.reference_window.start}, ${r.reference_window.end}) vs [${r.current_window.start}, ${r.current_window.end}) of ${r.dataset_id}. ` +
                   (r.report.affected_variables.length ? `Affected: ${r.report.affected_variables.join(", ")}.` : "")
                 : "Compare two windows on the Telemetry page. Twinie does not detect regime boundaries automatically."}
            </p>
          </Panel>
          <Panel title="Latest causal analysis">
            {s.discovery ? (
              <div className="stack">
                <div className="row"><span className="muted">Discovery</span><StatusBadge status={s.discovery.report.status} />
                  <span className="mono">{s.discovery.config.algorithm}/{s.discovery.config.ci_test}</span></div>
                <div className="row"><span className="muted">Identification</span><StatusBadge status={s.identification?.identification.status} />
                  {s.identification && <span className="mono">{s.identification.identification.treatment} → {s.identification.identification.outcome}</span>}</div>
                <div className="row"><span className="muted">Estimate</span><StatusBadge status={s.estimate?.estimate.status} /></div>
                <div className="row"><Button onClick={() => go("graph")}>Graph</Button><Button onClick={() => go("intervention")}>Intervention</Button>{s.identification && <Button onClick={() => go("results")}>Results</Button>}</div>
              </div>
            ) : <p className="muted" style={{ margin: 0 }}>No discovery has been run in this session.</p>}
          </Panel>
        </div>
      </div>

      <Panel title="Recent investigations" className="mt" actions={<Button onClick={() => go("history")}>All</Button>}>
        {recent.length ? (
          <div className="scroll-x"><table>
            <thead><tr><th>Investigation</th><th>Effect</th><th>Identification</th><th>Estimate</th><th>Saved</th></tr></thead>
            <tbody>
              {recent.map((i) => (
                <tr key={i.investigation_id} className="clickable" onClick={() => onOpenInvestigation(i.investigation_id)}>
                  <td>{i.title}</td><td className="mono">{i.treatment} → {i.outcome}</td>
                  <td><StatusBadge status={i.identification_status} /></td><td><StatusBadge status={i.estimate_status} /></td>
                  <td className="muted">{new Date(i.created_at).toLocaleDateString()}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
        ) : <Empty title="No saved investigations">Run an analysis and save it from the Results page.</Empty>}
      </Panel>

      <div style={{ marginTop: 16 }}>
        <Disclosure title="How to read Twinie">
          <ul className="plain">
            <li><b>Establishes:</b> an effect only after the graph identifies it <i>and</i> the estimator's checks pass. An association is not a cause.</li>
            <li><b>Abstains:</b> when it cannot answer, and says why. An abstention is a result, not an error.</li>
            <li><b>Synthetic:</b> the built-in simulator is synthetic. Nothing here is validated on real equipment, and Twinie never operates equipment.</li>
          </ul>
        </Disclosure>
      </div>
    </>
  );
}
