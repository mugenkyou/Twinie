// Upload -> Setup -> Prepare -> Timeline. Every number and every progress step comes from an API response.
import { useEffect, useRef, useState, type DragEvent } from "react";
import { api } from "../api/client";
import type { DatasetPreview, DatasetSummary, RouteDecision, ScenarioCard } from "../api/types";
import { TimeSeries } from "../components/charts";
import { InvestigationPipeline, useExecution } from "../components/InvestigationPipeline";
import { RoutingInspector } from "../components/RoutingInspector";
import { Button, Callout, Empty, ErrorText, KV, List, Panel, StatusBadge, fmt, useAction } from "../components/ui";
import { useSession, type Prep, type PrepStep } from "../state";
import { DEFAULTS } from "./Discovery";

export function Start() {
  const { s, go, addDataset, setQuality } = useSession();
  const [preview, setPreview] = useState<DatasetPreview | null>(null);
  const [card, setCard] = useState<ScenarioCard | null>(null);
  const [seed, setSeed] = useState("");
  const [generic, setGeneric] = useState(false);
  const [drag, setDrag] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const act = useAction();
  const scen = useAction();
  const ds = s.dataset;
  const quality = ds ? s.quality[ds.dataset_id] : undefined;
  const isGeneric = ds?.schema_kind === "generic";

  useEffect(() => { api.scenarioCard().then(setCard).catch(() => setCard(null)); }, []);
  useEffect(() => {
    let alive = true;
    setPreview(null);
    if (ds) api.preview(ds.dataset_id, 15, 300).then((p) => { if (alive) setPreview(p); }).catch(() => undefined);
    return () => { alive = false; };
  }, [ds?.dataset_id]);

  const upload = (file: File | undefined | null) => {
    if (!file) return;
    act.run(async () => {
      const d = await api.uploadCsv(file, generic);
      addDataset(d);
      setQuality(await api.assessQuality(d.dataset_id));
    });
  };
  const startScenario = (withSeed: boolean) => scen.run(async () => {
    let n: number | null = null;
    if (withSeed) {
      n = Number(seed);
      if (seed.trim() === "" || !Number.isInteger(n) || n < 0) throw new Error("Seed must be a whole number ≥ 0.");
    }
    const d = await api.loadScenario(n);
    addDataset(d);
    setQuality(await api.assessQuality(d.dataset_id));
  });
  const onDrop = (e: DragEvent) => { e.preventDefault(); setDrag(false); upload(e.dataTransfer.files?.[0]); };
  const sc = ds?.scenario ?? null;
  const trend = (name: string) => {
    const values = preview?.series[name];
    if (!values || !sc) return null;
    return <div key={name}><div className="stat-label">{name}</div>
      <TimeSeries name={name} values={values} stride={preview!.series_stride} height={120}
        windows={[{ label: "incident", start: sc.windows.incident.start, end: sc.windows.incident.end, color: "#f4c542" }]} /></div>;
  };

  return (
    <div className="start-shell">
      <header className="start-topbar">
        <div className="brand" style={{ padding: 0 }}>
          <img className="brand-mark" src="/logo.png" alt="" width={36} height={36} />
          <div>Twinie<small>Agentic Causal Investigation</small></div>
        </div>
        <div className="row">
          <Button onClick={() => go("history")}>Past investigations</Button>
          <Button onClick={() => go("settings")}>Settings</Button>
        </div>
      </header>
      <div className="start-container">
        <section className="start-hero">
          <div className="eyebrow">Causal intelligence for industrial telemetry</div>
          <h1>Don't just detect what changed. Investigate why it changed.</h1>
          <p>Investigate industrial telemetry, discover causal relationships and evaluate what happens when operating conditions change.</p>
        </section>

        {!ds && <div className="grid cols-2" data-testid="entry-paths">
          <Panel title="Explore a factory investigation" actions={<span className="badge good">Recommended starting experience</span>}>
            <div className="stack" data-testid="scenario-card">
              <strong>{card?.title ?? "Factory Cooling Failure"}</strong>
              <p style={{ margin: 0 }}>Start with a generated factory incident. Twinie will prepare industrial telemetry and investigate why the machine is overheating.</p>
              {card && <>
                <p className="muted" style={{ margin: 0 }}>{card.description}</p>
                <KV rows={[
                  ["Observations", card.n_observations.toLocaleString()], ["Variables", card.n_variables],
                  ["Operating regimes", `baseline rows ${card.windows.baseline.start}–${card.windows.baseline.end - 1}, incident rows ${card.windows.incident.start}–${card.windows.incident.end - 1}`],
                  ["Load time", `about ${card.approx_load_seconds} s (pre-generated; its graph is still computed by the engine)`],
                ]} />
                <div className="grid cols-3">
                  {card.preview_variables.map((v) => <div key={v}><div className="stat-label">{v}</div>
                    <TimeSeries name={v} values={card.series[v]} stride={card.series_stride * 1} height={90}
                      windows={[{ label: "incident", start: card.windows.incident.start / card.series_stride, end: card.windows.incident.end / card.series_stride, color: "#f4c542" }]} /></div>)}
                </div>
                <p className="muted" style={{ margin: 0 }}>{card.data_notice}</p>
              </>}
              <div className="row">
                <Button primary busy={scen.busy} onClick={() => startScenario(false)}>Start investigation</Button>
                <input aria-label="Scenario seed" placeholder="seed (optional)" value={seed} onChange={(e) => setSeed(e.target.value)} style={{ width: 130 }} />
                <Button busy={scen.busy} onClick={() => startScenario(true)}>Generate a fresh scenario</Button>
              </div>
              <ErrorText error={scen.error} />
            </div>
          </Panel>

          <Panel title="Upload your own data">
            <div className="stack">
              <input ref={input} type="file" accept=".csv,text/csv" aria-label="Upload CSV dataset" style={{ display: "none" }}
                     onChange={(e) => { upload(e.target.files?.[0]); e.target.value = ""; }} />
              <div className={`dropzone${drag ? " active" : ""}`} onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
                   onDragLeave={() => setDrag(false)} onDrop={onDrop}>
                <strong>{act.busy ? "Uploading and checking the file…" : "Drag and drop an industrial telemetry CSV here"}</strong>
                <div className="muted" style={{ margin: "4px 0 14px" }}>Comma-separated UTF-8 CSV with a header row</div>
                <div className="row" style={{ justifyContent: "center" }}>
                  <Button primary busy={act.busy} onClick={() => input.current?.click()}>Select CSV file</Button>
                </div>
              </div>
              <label className="check"><input type="checkbox" aria-label="Generic column names" checked={generic} onChange={(e) => setGeneric(e.target.checked)} />
                <span>My columns are not the eight factory variables (generic upload). Discovery and the graph run; the one-question pipeline needs the factory columns.</span></label>
              <ErrorText error={act.error} />
            </div>
          </Panel>
        </div>}

        {ds && (
          <Panel title={sc ? `Investigation briefing · ${sc.title}` : "Uploaded dataset"}>
            <div className="stack" data-testid="dataset-summary">
              <div className="row" style={{ justifyContent: "space-between" }}>
                <strong>{ds.label ?? ds.dataset_id}</strong>
                <span className="row">{ds.synthetic && <span className="badge warning">synthetic</span>}<StatusBadge status={quality?.status ?? "loaded"} /></span>
              </div>
              {sc && <>
                <p style={{ margin: 0 }}>{sc.description}</p>
                <p className="muted" style={{ margin: 0 }}><b>{sc.data_notice}</b> Source: {sc.origin === "canonical" ? "pre-generated canonical run" : "freshly generated"}, seed {sc.seed}.</p>
              </>}
              <KV rows={[
                ["Dimensions", `${ds.row_count.toLocaleString()} rows × ${ds.columns.length} columns`],
                ...(sc ? [["Observation range", `0 – ${ds.row_count - 1}`] as [string, string],
                  ["Baseline window", `rows ${sc.windows.baseline.start}–${sc.windows.baseline.end - 1} (${sc.windows.baseline.label})`] as [string, string],
                  ["Incident window", `rows ${sc.windows.incident.start}–${sc.windows.incident.end - 1} (${sc.windows.incident.label}); boundary at observation ${sc.windows.incident.start}`] as [string, string]] : []),
                ["Missing cells", String(Object.values(ds.missing).reduce((a, b) => a + b, 0))],
                ["Data quality", quality ? `${quality.status} · ${quality.n_issues} issue(s)` : "not assessed"],
              ]} />
              {quality?.issues.map((i) => <Callout key={i.code + i.message} tone={i.severity === "FAIL" ? "critical" : "warning"} title={i.code}>{i.message}</Callout>)}
              {sc && preview && <div className="grid cols-3" data-testid="briefing-trends">{sc.preview_variables.map(trend)}</div>}
              {sc && <p className="muted" style={{ margin: 0 }}>The shaded band is the incident window. A change in a trend does not by itself explain why it changed.</p>}
              <div className="row">
                <Button primary disabled={quality?.status === "FAIL"} onClick={() => go(isGeneric ? "manual" : "configure")}>
                  {sc ? "Continue to the investigation question →" : isGeneric ? "Configure discovery →" : "Configure Investigation →"}</Button>
              </div>
            </div>
          </Panel>
        )}

        {ds && preview && !sc && (
          <Panel title={`Dataset Preview · first ${preview.rows.length} rows`}>
            <div className="table-wrap" style={{ maxHeight: 360 }}>
              <table>
                <thead><tr><th>#</th>{ds.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
                <tbody>{preview.rows.map((r, i) => (
                  <tr key={i}><td className="muted">{i}</td>{ds.columns.map((c) => <td key={c} className="mono">{r[c] ?? "∅"}</td>)}</tr>
                ))}</tbody>
              </table>
            </div>
          </Panel>
        )}
      </div>
    </div>
  );
}

const num = (text: string, name: string) => {
  const v = Number(text);
  if (text.trim() === "" || !Number.isFinite(v)) throw new Error(`${name} must be a number.`);
  return v;
};

export function Setup() {
  const { s, go, addDataset, setQuality, setRegime, setDiscovery, setIdentification, setEstimate, setPrep, setActiveInvestigationId } = useSession();
  // A window created by an earlier run points back to the uploaded file, which is what gets configured.
  const root = s.dataset?.parent_dataset_id ? s.datasets.find((d) => d.dataset_id === s.dataset!.parent_dataset_id) ?? s.dataset : s.dataset;
  const [outcome, setOutcome] = useState(s.prep?.outcome ?? "");
  const [treatment, setTreatment] = useState(s.prep?.treatment ?? "");
  const last = s.prep && s.prep.parentId === root?.dataset_id ? s.prep : null;
  const [win, setWin] = useState({ bs: String(last?.baseline.start ?? 0), be: String(last?.baseline.end ?? root?.row_count ?? ""),
    compare: Boolean(last?.incident), is: String(last?.incident?.start ?? ""), ie: String(last?.incident?.end ?? root?.row_count ?? "") });
  const [values, setValues] = useState({ baseline: "", target: "" });
  const [sampled, setSampled] = useState<DatasetPreview | null>(null);
  const [ack, setAck] = useState(false);
  const [method, setMethod] = useState({ ci_test: DEFAULTS.ci_test as "kci" | "fisherz_power", alpha: String(DEFAULTS.alpha), max_samples: String(DEFAULTS.max_samples) });
  const [single, setSingle] = useState(false);
  const [continuity, setContinuity] = useState(false);
  const [steps, setSteps] = useState<PrepStep[]>([]);
  const act = useAction();

  useEffect(() => {
    let alive = true;
    if (root) api.preview(root.dataset_id, 1, 600).then((p) => { if (alive) setSampled(p); }).catch(() => undefined);
    return () => { alive = false; };
  }, [root?.dataset_id]);
  // Suggested contrast, as the engine's own default: treatment mean versus mean + 0.5 SD (from sampled rows).
  useEffect(() => {
    const v = (sampled?.series[treatment] ?? []).filter((x, i): x is number =>
      x !== null && i * sampled!.series_stride >= Number(win.bs) && i * sampled!.series_stride < Number(win.be));
    if (v.length < 2) return;
    const mean = v.reduce((a, b) => a + b, 0) / v.length;
    const sd = Math.sqrt(v.reduce((a, b) => a + (b - mean) ** 2, 0) / (v.length - 1));
    setValues({ baseline: mean.toFixed(3), target: (mean + 0.5 * sd).toFixed(3) });
  }, [treatment, sampled, win.bs, win.be]);

  if (!root) return <Empty title="No dataset loaded" action={<Button primary onClick={() => go("welcome")}>Upload Dataset</Button>}>Upload a CSV first.</Empty>;
  const hasSetpoints = root.columns.includes("machine_load_setpoint") && root.columns.includes("coolant_setpoint");
  const tiers = hasSetpoints && ack;

  const prepare = () => act.run(async () => {
    const n = root.row_count;
    const window = (a: string, b: string, name: string) => {
      const start = num(a, `${name} start`), end = num(b, `${name} end`);
      if (!Number.isInteger(start) || !Number.isInteger(end) || start < 0 || end > n || start >= end)
        throw new Error(`${name} window needs whole numbers with 0 ≤ start < end ≤ ${n}.`);
      return { start, end };
    };
    const base = window(win.bs, win.be, "Baseline");
    const incident = win.compare ? window(win.is, win.ie, "Incident") : null;
    const contrast = treatment ? { baseline: num(values.baseline, "Baseline value"), target: num(values.target, "Target value") } : null;

    const alpha = num(method.alpha, "alpha"), maxSamples = num(method.max_samples, "Sample budget");
    if (alpha <= 0 || alpha >= 1) throw new Error("alpha must be between 0 and 1.");
    if (!Number.isInteger(maxSamples) || maxSamples < 1) throw new Error("Sample budget must be a whole number ≥ 1.");

    const log: PrepStep[] = [];
    const prep: Prep = { parentId: root.dataset_id, datasetId: root.dataset_id, outcome, treatment, baseline: base, incident,
                         regime: null, investigationId: null, steps: log };
    const step = async <T,>(label: string, call: () => Promise<T>, describe: (r: T) => string): Promise<T> => {
      const entry: PrepStep = { label, status: "running", detail: "", ms: null };
      log.push(entry);
      setSteps([...log]);
      const t0 = performance.now();
      try {
        const r = await call();
        Object.assign(entry, { status: "ok", detail: describe(r), ms: performance.now() - t0 });
        return r;
      } catch (e) {
        Object.assign(entry, { status: "failed", detail: e instanceof Error ? e.message : String(e), ms: performance.now() - t0 });
        throw e;
      } finally {
        setSteps([...log]);
        setPrep({ ...prep, steps: [...log] });
      }
    };

    const quality = await step("Data quality", () => api.assessQuality(root.dataset_id), (q) => `${q.status} · ${q.n_issues} issue(s)`);
    setQuality(quality);
    if (quality.status === "FAIL") throw new Error("Data quality failed, so no causal analysis is run on this data.");
    if (incident) {
      prep.regime = await step("Regime comparison", () => api.assessRegime(root.dataset_id, {
        reference_start: base.start, reference_end: base.end, current_start: incident.start, current_end: incident.end,
      }), (r) => r.report.status);
      setRegime(prep.regime);
    }
    let data: DatasetSummary = root;
    if (base.start !== 0 || base.end !== n) {
      data = await step("Analysis window", () => api.createWindow(root.dataset_id, base.start, base.end, "baseline"),
                        (d) => `${d.row_count} rows [${base.start}, ${base.end})`);
    }
    prep.datasetId = data.dataset_id;
    addDataset(data);
    const disc = await step(`Causal discovery (FCI, ${method.ci_test})`, () => api.discover({
      ...DEFAULTS, dataset_id: data.dataset_id, ci_test: method.ci_test, alpha, max_samples: maxSamples,
      enforce_setpoint_tiers: tiers, acknowledge_setpoint_exogeneity: tiers,
    }), (d) => `${d.report.status} · ${d.report.edges.length} edges`);
    if (disc.report.status !== "SUCCESS") throw new Error("Discovery reports insufficient data, so there is no graph to continue with.");
    const model = await step("Partial SCM", () => api.buildModel(data.dataset_id, disc.report_id), (m) => m.model_id);
    setDiscovery(disc, model);

    if (treatment && contrast) {
      const ids = { dataset_id: data.dataset_id, report_id: disc.report_id, model_id: model.model_id };
      const ident = await step("Effect identification", () => api.identify({ ...ids, treatment, outcome }), (i) => i.identification.status);
      setIdentification(ident);
      let estimateId: string | null = null;
      if (ident.identification.status === "IDENTIFIED") {
        const est = await step("Effect estimation", () => api.estimate({
          ...ids, identification_id: ident.identification_id, target_value: contrast.target, baseline_value: contrast.baseline,
          single_regime_confirmed: single, temporal_continuity_confirmed: continuity,
        }), (e) => e.estimate.status);
        setEstimate(est);
        estimateId = est.estimate_id;
      }
      const inv = await step("Save investigation", () => api.saveInvestigation({
        title: `${treatment} → ${outcome}`, ...ids, identification_id: ident.identification_id, estimate_id: estimateId, notes: null,
      }), (i) => i.investigation_id);
      prep.investigationId = inv.investigation_id;
      setActiveInvestigationId(inv.investigation_id);
    }
    setPrep({ ...prep, steps: [...log] });
    go("overview");
  });

  const field = (label: string, value: string, set: (v: string) => void) => (
    <label className="field">{label}<input aria-label={label} value={value} onChange={(e) => set(e.target.value)} /></label>
  );

  if (act.busy || (act.error && steps.length > 0)) {
    const done = steps.filter((x) => x.status === "ok").length;
    const planned = 3 + (win.compare ? 1 : 0) + (Number(win.bs) !== 0 || Number(win.be) !== root.row_count ? 1 : 0) + (treatment ? 3 : 0);
    const pct = Math.min(100, Math.round((done / planned) * 100));
    return (
      <div className="stack">
        <div className="page-head"><div><div className="eyebrow">Preparing investigation</div>
          <h1>{act.error ? "Preparation stopped" : `Processing ${root.label ?? root.dataset_id}… ${pct}%`}</h1>
          <p>{done} of up to {planned} engine steps finished. Each line appears when the engine is called and updates when it answers.</p></div></div>
        <div className="progress" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}><div style={{ width: `${pct}%` }} /></div>
        <ErrorText error={act.error} />
        {act.error && <div className="row"><Button onClick={() => { setSteps([]); act.setError(null); }}>← Back to setup</Button></div>}
        <StepList steps={steps} />
        <Panel title="Live Engine Execution Log">
          <div className="engine-log mono">
            {steps.map((x) => <div key={x.label}><span>[{x.status.toUpperCase()}]</span> {x.label}{x.detail && ` · ${x.detail}`}</div>)}
          </div>
        </Panel>
      </div>
    );
  }

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <div className="eyebrow">Step 2 · Investigation Setup</div>
          <h1>Configure dataset &amp; operating windows</h1>
          <p>{root.label ?? root.dataset_id} · {root.row_count.toLocaleString()} rows. Roles and assumptions are yours to declare; Twinie does not guess them.</p>
        </div>
        <Button onClick={() => go("welcome")}>← Back to Upload</Button>
      </div>
      <div className="grid cols-2">
        <Panel title="1. Target variables">
          <div className="stack">
            <label className="field">Outcome variable
              <select aria-label="Outcome variable" value={outcome} onChange={(e) => { setOutcome(e.target.value); if (e.target.value === treatment) setTreatment(""); }}>
                <option value="">Select…</option>{root.columns.map((c) => <option key={c}>{c}</option>)}
              </select>
            </label>
            <label className="field">Treatment variable (optional)
              <select aria-label="Treatment variable" value={treatment} onChange={(e) => setTreatment(e.target.value)}>
                <option value="">None (graph only)</option>{root.columns.filter((c) => c !== outcome).map((c) => <option key={c}>{c}</option>)}
              </select>
            </label>
            {treatment && <div className="grid cols-2">
              {field("Baseline value", values.baseline, (v) => setValues((x) => ({ ...x, baseline: v })))}
              {field("Target value", values.target, (v) => setValues((x) => ({ ...x, target: v })))}
            </div>}
          </div>
        </Panel>
        <Panel title={`2. Operating windows (rows 0 to ${root.row_count})`}>
          <div className="stack">
            <div className="grid cols-2">
              {field("Baseline start row", win.bs, (v) => setWin((x) => ({ ...x, bs: v })))}
              {field("Baseline end row (exclusive)", win.be, (v) => setWin((x) => ({ ...x, be: v })))}
            </div>
            <label className="check"><input type="checkbox" aria-label="Compare an incident window" checked={win.compare}
              onChange={(e) => setWin((x) => ({ ...x, compare: e.target.checked }))} /><span>Compare an incident window (drift and regime check)</span></label>
            {win.compare && <div className="grid cols-2">
              {field("Incident start row", win.is, (v) => setWin((x) => ({ ...x, is: v })))}
              {field("Incident end row (exclusive)", win.ie, (v) => setWin((x) => ({ ...x, ie: v })))}
            </div>}
            <p className="muted" style={{ margin: 0 }}>Discovery and estimation use the baseline window only.</p>
          </div>
        </Panel>
      </div>
      <Panel title="3. Assumptions you can vouch for">
        <div className="stack">
          {hasSetpoints && <label className="check"><input type="checkbox" aria-label="Acknowledge setpoint exogeneity" checked={ack} onChange={(e) => setAck(e.target.checked)} />
            <span><code>machine_load_setpoint</code> and <code>coolant_setpoint</code> have no observed or latent causes in this plant. This is background knowledge, not a finding; it orients edges out of setpoints, so those directions are supplied by you and are not learned from the data. It may also remove an edge between the two setpoints. Use it with Fisher-Z: in this project's scenario-B evaluation, setpoint tiers with KCI produced biased identifications.</span></label>}
          <label className="check"><input type="checkbox" aria-label="Single regime confirmed" checked={single} onChange={(e) => setSingle(e.target.checked)} />
            <span>The baseline window is one operating regime (required by the estimator)</span></label>
          <label className="check"><input type="checkbox" aria-label="Temporal continuity confirmed" checked={continuity} onChange={(e) => setContinuity(e.target.checked)} />
            <span>Rows are consecutive in time (enables the block bootstrap)</span></label>
          <p className="muted" style={{ margin: 0 }}>FCI discovery. These start at the engine's defaults; change them if your data calls for it.</p>
          <div className="grid cols-3">
            <label className="field">CI test
              <select aria-label="CI test" value={method.ci_test} onChange={(e) => setMethod((m) => ({ ...m, ci_test: e.target.value as typeof m.ci_test }))}>
                <option value="kci">KCI{DEFAULTS.ci_test === "kci" ? " (default)" : ""}</option><option value="fisherz_power">Fisher-Z, power-aware{(DEFAULTS.ci_test as string) === "fisherz_power" ? " (default)" : ""}</option>
              </select>
            </label>
            {field("alpha", method.alpha, (v) => setMethod((m) => ({ ...m, alpha: v })))}
            {field(`Sample budget (max rows)`, method.max_samples, (v) => setMethod((m) => ({ ...m, max_samples: v })))}
          </div>
          <MethodInfo ci={method.ci_test} />
          <div className="row"><Button primary busy={act.busy} disabled={!outcome} onClick={prepare}>Prepare Investigation →</Button></div>
          <ErrorText error={act.error} />
        </div>
      </Panel>
    </div>
  );
}

/** What each selectable CI test is, in the engine's own terms. Kept next to the selector so the choice is informed. */
const METHOD_INFO = {
  kci: {
    name: "KCI: Kernel Conditional Independence",
    what: "A kernel-based conditional independence test that can model nonlinear statistical relationships, run inside FCI. Its behaviour depends on data characteristics, sample size and computational settings.",
    assumes: "Independent, identically distributed rows; a binary 0/1 column such as failure goes through a numeric kernel.",
    limits: "In one synthetic check it returned few edges and missed links when a variable closely tracks its setpoint (cause not established). Rows in time order are not independent.",
    cost: "Cost grows steeply with the sample budget; about 50 s at 400 rows and minutes at 1000 on one synthetic dataset.",
  },
  fisherz_power: {
    name: "Fisher-Z: partial-correlation test (power-aware variant, under FCI)",
    what: "A partial-correlation conditional independence test. It is computationally efficient under linear, roughly Gaussian assumptions, but can be unreliable when they are violated. This variant never accepts independence unless the test had power to detect the configured minimum effect, and otherwise keeps the edge.",
    assumes: "Linear relationships; failure is treated as 0/1 in a linear-probability approximation; autocorrelation is corrected with an effective sample size when rows are in time order.",
    limits: "Keeping edges it cannot rule out makes graphs denser. In a synthetic sweep with the default minimum detectable effect, 400 to 2000 rows returned every possible adjacency (no information) and 5000 rows still had about half its edges not direct links. Raising the minimum detectable effect removes them but can also drop real links.",
    cost: "Seconds, even with thousands of rows.",
  },
} as const;

function MethodInfo({ ci }: { ci: keyof typeof METHOD_INFO }) {
  const m = METHOD_INFO[ci];
  return (
    <div className="callout" data-testid="method-info">
      <strong>{m.name}{ci === (DEFAULTS.ci_test as string) ? " · engine default" : ""}</strong>
      {m.what}
      <ul className="plain">
        <li><b>Assumes:</b> {m.assumes}</li><li><b>Limitations:</b> {m.limits}</li><li><b>Computation:</b> {m.cost}</li>
      </ul>
    </div>
  );
}

export function StepList({ steps }: { steps: PrepStep[] }) {
  return (
    <Panel title="Preparing investigation">
      <ol className="timeline-list" role="status">
        {steps.map((x) => (
          <li key={x.label} className="timeline-item">
            <span className="timeline-time">{x.ms === null ? "…" : `${fmt(x.ms / 1000, 2)} s`}</span>
            <div><strong>{x.label}</strong> <StatusBadge status={x.status} /><div className="muted">{x.detail}</div></div>
          </li>
        ))}
      </ol>
    </Panel>
  );
}

export function Timeline() {
  const { s, go } = useSession();
  const live = useExecution(s.activeRunId ?? null);
  const [route, setRoute] = useState<RouteDecision | null>(null);
  const act = useAction();
  return (
    <div className="stack">
      <div className="page-head"><div><div className="eyebrow">Workspace</div><h1>Execution Timeline</h1>
        <p>The engine calls made for this investigation, with their real results and durations.</p></div></div>
      {s.prep ? <StepList steps={s.prep.steps} />
        : <Empty title="Nothing prepared in this session" action={<Button primary onClick={() => go("configure")}>Investigation Setup</Button>}>Prepare an investigation to see its steps.</Empty>}
      {s.discovery && <Panel title="Method assumptions"><List items={s.discovery.report.assumptions ?? []} /></Panel>}
      {s.dataset && <Panel title="NeuroRoute" actions={<Button busy={act.busy} onClick={() => act.run(async () => setRoute(await api.route(s.dataset!.dataset_id, false)))}>Ask for a recommendation</Button>}>
        <p className="muted">Advisory only: it does not change the results above.</p>
        <ErrorText error={act.error} />
        {route?.dataset_id === s.dataset.dataset_id && <RoutingInspector d={route} />}
      </Panel>}
      {live.rec && <InvestigationPipeline rec={live.rec} mode="live" title="Latest one-question run" />}
    </div>
  );
}
