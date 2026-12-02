import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { DatasetPreview } from "../api/types";
import { Button, Callout, ErrorText, Panel, StatusBadge, fmt, useAction } from "../components/ui";
import { useSession } from "../state";

function Sparkline({ values }: { values: (number | null)[] }) {
  const nums = values.filter((v): v is number => v !== null);
  if (nums.length < 2) return <span className="muted">no numeric data</span>;
  let lo = Infinity, hi = -Infinity;
  for (const v of nums) { if (v < lo) lo = v; if (v > hi) hi = v; }
  const span = hi - lo || 1;
  const pts = values.map((v, i) => (v === null ? null : `${(i / (values.length - 1)) * 300},${32 - ((v - lo) / span) * 30}`));
  const segs: string[][] = [[]];
  pts.forEach((p) => (p ? segs[segs.length - 1].push(p) : segs.push([]))); // gaps for missing values
  return (
    <svg viewBox="0 0 300 34" preserveAspectRatio="none" aria-hidden>
      {segs.filter((s) => s.length > 1).map((s, i) => (
        <polyline key={i} points={s.join(" ")} fill="none" stroke="var(--accent)" strokeWidth={1.4} vectorEffect="non-scaling-stroke" />
      ))}
    </svg>
  );
}

function num(v: string): number | null {
  return v.trim() === "" ? null : Number(v);
}

export function Telemetry() {
  const { s, addDataset, selectDataset, setQuality, setRegime, go } = useSession();
  const ds = s.dataset;
  const [seed, setSeed] = useState("42");
  const [samples, setSamples] = useState("");
  const [preview, setPreview] = useState<DatasetPreview | null>(null);
  const [win, setWin] = useState({ start: "0", end: "", label: "" });
  const [reg, setReg] = useState({ rs: "", re: "", cs: "", ce: "" });
  const fileRef = useRef<HTMLInputElement>(null);
  const load = useAction(), quality = useAction(), regime = useAction(), windowAct = useAction();

  useEffect(() => {
    setPreview(null);
    if (!ds) return;
    api.preview(ds.dataset_id).then(setPreview).catch(() => undefined);
    const half = Math.floor(ds.row_count / 2);
    setReg({ rs: "0", re: String(half), cs: String(half), ce: String(ds.row_count) }); // editable default: halves
    setWin({ start: "0", end: String(half), label: "" });
  }, [ds?.dataset_id]);

  const q = ds ? s.quality[ds.dataset_id] : undefined;
  const r = ds ? s.regime[ds.dataset_id] : undefined;

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Telemetry</h1>
          <p>Load data, check its quality and regime, and choose the observation window that discovery will use.
            Discovery assumes one homogeneous regime: split windows at known changes.</p>
        </div>
      </div>

      <div className="grid cols-2">
        <Panel title="Load data">
          <div className="stack">
            <div className="row">
              <label className="field">Seed<input aria-label="Simulator seed" value={seed} onChange={(e) => setSeed(e.target.value)} style={{ width: 90 }} /></label>
              <label className="field">Samples (blank = config)<input aria-label="Simulator samples" value={samples} onChange={(e) => setSamples(e.target.value)} style={{ width: 150 }} /></label>
              <div style={{ alignSelf: "flex-end" }}>
                <Button primary busy={load.busy} onClick={() => load.run(async () => addDataset(await api.loadSimulator(num(seed), num(samples))))}>
                  Load simulator telemetry
                </Button>
              </div>
            </div>
            <div className="row">
              <input ref={fileRef} type="file" accept=".csv,text/csv" aria-label="CSV file" />
              <Button busy={load.busy} onClick={() => load.run(async () => {
                const f = fileRef.current?.files?.[0];
                if (!f) throw new Error("Choose a CSV file first.");
                addDataset(await api.uploadCsv(f));
              })}>Upload CSV</Button>
            </div>
            <p className="muted">CSV columns must be a subset of the observable factory variables and numeric. Hidden simulator columns are rejected.</p>
            <ErrorText error={load.error} />
          </div>
        </Panel>
        <Panel title="Datasets in this session">
          {s.datasets.length ? (
            <div className="table-wrap"><table>
              <thead><tr><th>Dataset</th><th>Source</th><th>Rows</th><th>Lineage</th></tr></thead>
              <tbody>
                {s.datasets.map((d) => (
                  <tr key={d.dataset_id} className="clickable" onClick={() => selectDataset(d)}
                      style={d.dataset_id === ds?.dataset_id ? { boxShadow: "inset 2px 0 0 var(--accent)" } : undefined}>
                    <td><div>{d.label}</div><code className="muted">{d.dataset_id}</code></td>
                    <td>{d.source}{d.synthetic ? " · synthetic" : ""}</td>
                    <td>{d.row_count.toLocaleString()}</td>
                    <td className="muted">{d.window ? `[${d.window.start}, ${d.window.end}) of ${d.parent_dataset_id}` : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
          ) : <p className="muted">Nothing loaded yet.</p>}
        </Panel>
      </div>

      {ds && (
        <>
          <div className="grid cols-2" style={{ marginTop: 16 }}>
            <Panel title="Data quality" actions={<Button primary busy={quality.busy} onClick={() => quality.run(async () => setQuality(await api.assessQuality(ds.dataset_id)))}>Assess quality</Button>}>
              <div className="stack">
                <div className="row"><StatusBadge status={q?.status} />{q && <span className="muted">{q.n_rows.toLocaleString()} rows · {q.n_issues} issue(s)</span>}</div>
                {q?.issues.length ? (
                  <table data-testid="quality-issues"><thead><tr><th>Severity</th><th>Issue</th><th>Columns</th><th>Count</th></tr></thead>
                    <tbody>{q.issues.map((i, k) => (
                      <tr key={k}><td><StatusBadge status={i.severity} /></td><td>{i.message}</td><td className="mono">{i.affected_columns.join(", ")}</td><td>{i.count}</td></tr>
                    ))}</tbody></table>
                ) : q ? <p className="muted">No issues detected.</p> : null}
                <ErrorText error={quality.error} />
              </div>
            </Panel>
            <Panel title="Regime shift" actions={<Button busy={regime.busy} onClick={() => regime.run(async () => setRegime(await api.assessRegime(ds.dataset_id, {
              reference_start: Number(reg.rs), reference_end: Number(reg.re), current_start: Number(reg.cs), current_end: Number(reg.ce),
            })))}>Compare windows</Button>}>
              <div className="stack">
                <div className="form-grid">
                  <label className="field">Reference start<input aria-label="Reference start" value={reg.rs} onChange={(e) => setReg({ ...reg, rs: e.target.value })} /></label>
                  <label className="field">Reference end<input aria-label="Reference end" value={reg.re} onChange={(e) => setReg({ ...reg, re: e.target.value })} /></label>
                  <label className="field">Current start<input aria-label="Current start" value={reg.cs} onChange={(e) => setReg({ ...reg, cs: e.target.value })} /></label>
                  <label className="field">Current end<input aria-label="Current end" value={reg.ce} onChange={(e) => setReg({ ...reg, ce: e.target.value })} /></label>
                </div>
                <p className="muted">Row windows are half-open [start, end). The default compares the two halves; edit it to match known operating changes.</p>
                {r && (
                  <div className="stack" data-testid="regime-result">
                    <div className="row"><StatusBadge status={r.report.status} />
                      <span className="muted">{r.report.affected_variables.length ? `affected: ${r.report.affected_variables.join(", ")}` : "no variable changed beyond thresholds"}</span></div>
                    {r.report.distribution_changes.length > 0 && (
                      <div className="scroll-x"><table><thead><tr><th>Variable</th><th>Shift</th><th>Severity</th><th>Effect size</th></tr></thead>
                        <tbody>{r.report.distribution_changes.map((c) => (
                          <tr key={c.variable}><td className="mono">{c.variable}</td><td>{c.shift_types.join(", ")}</td><td>{c.severity}</td><td>{fmt(c.effect_size, 2)}</td></tr>
                        ))}</tbody></table></div>
                    )}
                  </div>
                )}
                <ErrorText error={regime.error} />
              </div>
            </Panel>
          </div>

          <Panel title="Observation window for analysis" className="" >
            <div className="row" style={{ marginTop: 4 }}>
              <label className="field">Start row<input aria-label="Window start" value={win.start} onChange={(e) => setWin({ ...win, start: e.target.value })} style={{ width: 110 }} /></label>
              <label className="field">End row (exclusive)<input aria-label="Window end" value={win.end} onChange={(e) => setWin({ ...win, end: e.target.value })} style={{ width: 140 }} /></label>
              <label className="field">Regime label<input aria-label="Window label" value={win.label} placeholder="e.g. pre_shift" onChange={(e) => setWin({ ...win, label: e.target.value })} style={{ width: 160 }} /></label>
              <div style={{ alignSelf: "flex-end" }} className="row">
                <Button primary busy={windowAct.busy} onClick={() => windowAct.run(async () =>
                  addDataset(await api.createWindow(ds.dataset_id, Number(win.start), Number(win.end), win.label.trim() || null)))}>
                  Create window dataset
                </Button>
                <Button onClick={() => go("discovery")}>Use current dataset for discovery →</Button>
              </div>
            </div>
            <p className="muted">A window is registered as a new dataset linked to its parent, so its lineage appears in every later report.</p>
            <ErrorText error={windowAct.error} />
          </Panel>

          <div className="grid cols-2" style={{ marginTop: 16 }}>
            <Panel title={`Variables · ${ds.label}`}>
              {preview ? ds.columns.map((c) => (
                <div className="spark" key={c}>
                  <span className="mono">{c}<br /><span className="muted">{ds.dtypes[c]}</span></span>
                  <Sparkline values={preview.series[c] ?? []} />
                  <span className={ds.missing[c] ? "error" : "muted"}>{ds.missing[c] ? `${ds.missing[c]} missing` : "0 missing"}</span>
                </div>
              )) : <p className="muted">Loading preview…</p>}
              {preview && <p className="muted">Sparklines show every {preview.series_stride}th row, in row order.</p>}
            </Panel>
            <Panel title="Preview (first 25 rows)">
              {preview && (
                <div className="table-wrap"><table data-testid="preview-table">
                  <thead><tr>{ds.columns.map((c) => <th key={c} className="mono">{c}</th>)}</tr></thead>
                  <tbody>{preview.rows.map((row, i) => (
                    <tr key={i}>{ds.columns.map((c) => <td key={c}>{row[c] === null ? <span className="error">NaN</span> : fmt(row[c] as number, 3)}</td>)}</tr>
                  ))}</tbody>
                </table></div>
              )}
            </Panel>
          </div>
        </>
      )}
      {!ds && <Callout tone="info" title="No dataset selected">Load simulator telemetry or upload a CSV to begin.</Callout>}
    </>
  );
}
