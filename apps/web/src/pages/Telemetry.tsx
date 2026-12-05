import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { DatasetPreview } from "../api/types";
import { DistributionCompare, Sparkline, TimeSeries } from "../components/charts";
import { Button, Disclosure, Empty, ErrorText, Panel, Skeleton, StatusBadge, fmt, toast, useAction } from "../components/ui";
import { useSession } from "../state";

function num(v: string): number | null {
  return v.trim() === "" ? null : Number(v);
}

function int(v: string, label: string): number {
  const n = num(v);
  if (n === null || !Number.isInteger(n) || n < 0) {
    throw new Error(`${label} must be a whole number ≥ 0.`);
  }
  return n;
}

export function Telemetry() {
  const { s, addDataset, selectDataset, setQuality, setRegime, go } = useSession();
  const ds = s.dataset;
  const [seed, setSeed] = useState("42");
  const [samples, setSamples] = useState("");
  const [preview, setPreview] = useState<DatasetPreview | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [win, setWin] = useState({ start: "0", end: "", label: "" });
  const [reg, setReg] = useState({ rs: "", re: "", cs: "", ce: "" });
  const [tq, setTq] = useState("");
  const [sort, setSort] = useState<{ col: string; dir: 1 | -1 } | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const fileRef = useRef<HTMLInputElement>(null);
  const load = useAction(), quality = useAction(), regime = useAction(), windowAct = useAction();

  useEffect(() => {
    setPreview(null);
    setPreviewError(null);
    if (!ds) return;
    setPicked([ds.columns.includes("temperature") ? "temperature" : ds.columns[0]]);
    let alive = true; // ignore a slow response for a dataset the user has already left
    api.preview(ds.dataset_id, 25, 2000)
      .then((p) => { if (alive) setPreview(p); })
      .catch((e) => { if (alive) setPreviewError(e instanceof Error ? e.message : "Failed to load preview."); });
    const half = Math.floor(ds.row_count / 2);
    setReg({ rs: "0", re: String(half), cs: String(half), ce: String(ds.row_count) }); // editable default: halves
    setWin({ start: "0", end: String(half), label: "" });
    return () => { alive = false; };
  }, [ds?.dataset_id]);

  const q = ds ? s.quality[ds.dataset_id] : undefined;
  const r = ds ? s.regime[ds.dataset_id] : undefined;

  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Analysis · 1</div>
          <h1>Telemetry</h1>
          <p>Load data, check quality and regime, and choose the observation window discovery will use. Discovery assumes one regime: split at known changes.</p>
        </div>
      </div>

      <div className="grid cols-2">
        <Panel title="Load data" className="">
          <div className="stack">
            <div className="row">
              <label className="field">Seed<input aria-label="Simulator seed" value={seed} onChange={(e) => setSeed(e.target.value)} style={{ width: 90 }} /></label>
              <label className="field">Samples (blank = config)<input aria-label="Simulator samples" value={samples} onChange={(e) => setSamples(e.target.value)} style={{ width: 150 }} /></label>
              <div style={{ alignSelf: "flex-end" }}>
                <Button primary busy={load.busy} onClick={() => load.run(async () => {
                  const sd = num(seed), n = num(samples);
                  if ((sd !== null && (!Number.isInteger(sd) || sd < 0)) || (n !== null && (!Number.isInteger(n) || n < 1)))
                    throw new Error("Seed must be a whole number ≥ 0 and samples a whole number ≥ 1 (or blank).");
                  addDataset(await api.loadSimulator(sd, n));
                })}>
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
              <Button busy={load.busy} onClick={() => load.run(async () => {
                const res = await fetch("/sample-telemetry.csv");
                if (!res.ok) throw new Error("Sample file is unavailable.");
                addDataset(await api.uploadCsv(new File([await res.blob()], "sample-telemetry.csv", { type: "text/csv" })));
                toast("Sample loaded: 5,000 synthetic rows, one regime. Next: Discovery");
              })}>Load sample data</Button>
            </div>
            <p className="muted">Numeric columns from the observable factory variables only; hidden simulator columns are rejected. The simulator is synthetic. "Load sample data" uses 5,000 synthetic rows from one regime; <a href="/sample-telemetry.csv" download>download the CSV</a> to inspect it.</p>
            <ErrorText error={load.error} />
          </div>
        </Panel>
        <Panel title="Datasets in this session">
          {s.datasets.length ? (
            <div className="table-wrap"><table>
              <thead><tr><th>Dataset</th><th>Source</th><th>Rows</th><th>Lineage</th></tr></thead>
              <tbody>
                {s.datasets.map((d) => (
                  <tr key={d.dataset_id} onClick={() => selectDataset(d)}
                      className={`clickable${d.dataset_id === ds?.dataset_id ? " active" : ""}`}>
                    <td><div>{d.label}</div><code className="muted">{d.dataset_id}</code></td>
                    <td>{d.source}{d.synthetic ? " · synthetic" : ""}</td>
                    <td>{d.row_count.toLocaleString()}</td>
                    <td className="muted">{d.window ? `[${d.window.start}, ${d.window.end}) of ${d.parent_dataset_id}` : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
          ) : <Empty title="Nothing loaded yet">Load simulator telemetry or upload a CSV to start.</Empty>}
        </Panel>
      </div>

      {ds && (
        <div className="stack" style={{ marginTop: 16 }}>
          <div className="grid cols-2">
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
              reference_start: int(reg.rs, "Reference start"), reference_end: int(reg.re, "Reference end"),
              current_start: int(reg.cs, "Current start"), current_end: int(reg.ce, "Current end"),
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
                    {preview && r.report.distribution_changes.length > 0 && (
                      <Disclosure title="Why it was detected: reference vs current distributions" open>
                        <div className="grid cols-2">
                          {r.report.distribution_changes.slice(0, 4).map((c) => preview.series[c.variable] && (
                            <DistributionCompare key={c.variable} name={c.variable} values={preview.series[c.variable]} stride={preview.series_stride}
                              ref={{ start: r.reference_window.start, end: r.reference_window.end }} cur={{ start: r.current_window.start, end: r.current_window.end }} />
                          ))}
                        </div>
                        <p className="muted">Histograms use the sampled rows (every {preview.series_stride === 1 ? "" : `${preview.series_stride}th `}row) inside each window, with shared bins.</p>
                      </Disclosure>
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
                  addDataset(await api.createWindow(ds.dataset_id, int(win.start, "Start row"), int(win.end, "End row"), win.label.trim() || null)))}>
                  Create window dataset
                </Button>
                <Button onClick={() => go("discovery")}>Use current dataset for discovery →</Button>
              </div>
            </div>
            <p className="muted">A window is registered as a new dataset linked to its parent, so its lineage appears in every later report.</p>
            <ErrorText error={windowAct.error} />
          </Panel>

          <Panel title="Variable explorer" className="">
            {previewError ? <ErrorText error={previewError} /> : !preview ? <Skeleton height={220} /> : (
              <div className="main-side explorer">
                <div>
                  <div className="var-list" role="group" aria-label="Variables">
                    {ds.columns.map((c) => (
                      <button key={c} className="var-row" aria-pressed={picked.includes(c)} onClick={() => setPicked((p) => p.includes(c) ? p.filter((x) => x !== c) : [...p.slice(-2), c])}>
                        <span><span className="mono">{c}</span><br /><span className="muted" style={{ fontSize: 12.5 }}>{ds.dtypes[c]} · <span className={ds.missing[c] ? "error" : ""}>{ds.missing[c] ?? 0} missing</span></span></span>
                        <Sparkline values={preview.series[c] ?? []} />
                      </button>
                    ))}
                  </div>
                  <p className="muted" style={{ fontSize: 12.5 }}>Select up to 3 variables to compare. Each chart has its own axis.</p>
                </div>
                <div className="stack">
                  {picked.map((c) => preview.series[c] && (
                    <div key={c}><h3 className="mono" style={{ textTransform: "none" }}>{c}</h3>
                      <TimeSeries name={c} values={preview.series[c]} stride={preview.series_stride} height={picked.length > 1 ? 190 : 280}
                        events={c !== "failure" ? preview.series["failure"] : undefined}
                        onSelectRange={(a, b2) => { setWin((w) => ({ ...w, start: String(a), end: String(Math.min(ds.row_count, b2)) })); setReg((x) => ({ ...x, cs: String(a), ce: String(Math.min(ds.row_count, b2)) })); toast(`Rows ${a}–${b2} copied to the window and current-regime fields`); }}
                        windows={r ? [{ label: "reference", ...r.reference_window, color: "#6b6f66" }, { label: "current", ...r.current_window, color: "#b5620a" }] : undefined} />
                    </div>
                  ))}
                  {picked.length === 0 && <Empty title="Pick a variable">Choose one or more variables to see their trend.</Empty>}
                </div>
              </div>
            )}
          </Panel>

          <Panel title="Preview (first 25 rows)" className="" actions={<input aria-label="Search rows" placeholder="Filter rows (any value)" value={tq} onChange={(e) => setTq(e.target.value)} style={{ minHeight: 32 }} />}>
            {preview && (
              <div className="table-wrap"><table data-testid="preview-table">
                <thead><tr><th className="num">row</th>{ds.columns.map((c) => <th key={c} className="mono num" aria-sort={sort?.col === c ? (sort.dir === 1 ? "ascending" : "descending") : undefined} style={{ cursor: "pointer" }} onClick={() => setSort((x) => x?.col === c ? { col: c, dir: x.dir === 1 ? -1 : 1 } : { col: c, dir: 1 })}>{c}{sort?.col === c ? (sort.dir === 1 ? " ▲" : " ▼") : ""}</th>)}</tr></thead>
                <tbody>{preview.rows.map((row, i) => ({ row, i })).filter(({ row }) => !tq.trim() || Object.values(row).some((v) => String(v ?? "NaN").includes(tq.trim())))
                  .sort((p1, p2) => sort ? ((p1.row[sort.col] ?? -Infinity) as number) > ((p2.row[sort.col] ?? -Infinity) as number) ? sort.dir : -sort.dir : 0).map(({ row, i }) => (
                  <tr key={i}><td className="num muted">{preview.offset + i}</td>{ds.columns.map((c) => <td key={c} className="num">{row[c] === null ? <span className="error">NaN</span> : fmt(row[c] as number, 3)}</td>)}</tr>
                ))}</tbody>
              </table></div>
            )}
          </Panel>
        </div>
      )}
      {!ds && <div style={{ marginTop: 16 }}><Empty title="No dataset selected">Load simulator telemetry or upload a CSV to begin.</Empty></div>}
    </>
  );
}
