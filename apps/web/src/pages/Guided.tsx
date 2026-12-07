// Guided investigation: question -> NeuroRoute method review (human approval) -> real run -> results. Every number,
// stage and result below comes from an API response; nothing here is prewritten.
import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { DatasetSummary, HypothesisSet, InvestigationRun, RouteDecision, SimulationResult } from "../api/types";
import { InvestigationPipeline, useExecution } from "../components/InvestigationPipeline";
import { RoutingInspector } from "../components/RoutingInspector";
import { EstimateView, IdentificationView, ProvenanceView } from "../components/Report";
import { Button, Callout, Empty, ErrorText, KV, List, Panel, StatusBadge, fmt, useAction } from "../components/ui";
import { useSession, type Prep, type PrepStep } from "../state";
import { GraphExplorer } from "./Graph";
import { StepList } from "./Flow";

type Step = "question" | "method" | "running" | "results";
const STEPS: [Step, string][] = [["question", "Question"], ["method", "Method (NeuroRoute)"], ["running", "Run"], ["results", "Evidence"]];
const LIVE_KEY = "twinie.liveRun";

const wholeWindow = (a: string, b: string, name: string, n: number) => {
  const start = Number(a), end = Number(b);
  if (a.trim() === "" || b.trim() === "" || !Number.isInteger(start) || !Number.isInteger(end) || start < 0 || end > n || start >= end)
    throw new Error(`${name} window needs whole numbers with 0 ≤ start < end ≤ ${n}.`);
  return { start, end };
};

export function Guided() {
  const { s, go, addDataset, setQuality, setRegime, setPrep, setDiscovery, setIdentification, setEstimate, setActiveRunId, setActiveInvestigationId } = useSession();
  const root = s.dataset?.parent_dataset_id ? s.datasets.find((d) => d.dataset_id === s.dataset!.parent_dataset_id) ?? s.dataset : s.dataset;
  const sc = root?.scenario ?? null;
  const [liveId, setLiveId] = useState<string | null>(() => sessionStorage.getItem(LIVE_KEY));
  const [step, setStep] = useState<Step>(liveId ? "running" : "question");
  const [outcome, setOutcome] = useState(sc?.suggested_question.outcome ?? "");
  const [treatment, setTreatment] = useState(sc?.suggested_question.treatment ?? "");
  const [win, setWin] = useState({ bs: String(sc?.windows.baseline.start ?? 0), be: String(sc?.windows.baseline.end ?? root?.row_count ?? ""),
    compare: Boolean(sc), is: String(sc?.windows.incident.start ?? ""), ie: String(sc?.windows.incident.end ?? root?.row_count ?? "") });
  const [steps, setSteps] = useState<PrepStep[]>([]);
  const [target, setTarget] = useState<DatasetSummary | null>(null);
  const [decision, setDecision] = useState<RouteDecision | null>(null);
  const [exogenous, setExogenous] = useState(false);
  const [single, setSingle] = useState(false);
  const [continuity, setContinuity] = useState(false);
  const [ack, setAck] = useState(false);
  const [run, setRun] = useState<InvestigationRun | null>(null);
  const prepare = useAction();
  const approve = useAction();
  const live = useExecution(liveId);
  const liveStatus = live.rec?.overall_status;

  // When the live run ends, load the saved result it produced (a refresh keeps the run id for the tab).
  useEffect(() => {
    if (!liveId) return;
    if (live.error) { sessionStorage.removeItem(LIVE_KEY); return; }
    if (!liveStatus || liveStatus === "RUNNING") return;
    sessionStorage.removeItem(LIVE_KEY);
    api.investigationRun(liveId).then(async (r) => {
      setRun(r);
      setActiveRunId(r.run_id);
      if (r.investigation_id) setActiveInvestigationId(r.investigation_id);
      if (r.discovery?.report.status === "SUCCESS") {
        const m = await api.buildModel(r.discovery.dataset_id, r.discovery.report_id).catch(() => null);
        if (m) {
          setDiscovery(r.discovery, m);
          if (r.identification) setIdentification(r.identification);
          if (r.estimate) setEstimate(r.estimate);
        }
      }
      setStep("results");
    }).catch((e) => approve.setError(e instanceof Error ? e.message : String(e)));
  }, [liveId, liveStatus, live.error]);

  if (!root) return <Empty title="No dataset loaded" action={<Button primary onClick={() => go("welcome")}>Start</Button>}>Start with the factory scenario or upload a CSV.</Empty>;
  const n = root.row_count;

  const route = async (dataset: DatasetSummary, exo: boolean) => setDecision(await api.route(dataset.dataset_id, exo));

  const propose = () => prepare.run(async () => {
    if (!outcome || !treatment || outcome === treatment) throw new Error("Choose an outcome and a different treatment variable.");
    const base = wholeWindow(win.bs, win.be, "Baseline", n);
    const incident = win.compare ? wholeWindow(win.is, win.ie, "Incident", n) : null;
    const log: PrepStep[] = [];
    const prep: Prep = { parentId: root.dataset_id, datasetId: root.dataset_id, outcome, treatment, baseline: base, incident, regime: null, investigationId: null, steps: log };
    const doStep = async <T,>(label: string, call: () => Promise<T>, describe: (r: T) => string): Promise<T> => {
      const entry: PrepStep = { label, status: "running", detail: "", ms: null };
      log.push(entry); setSteps([...log]);
      const t0 = performance.now();
      try { const r = await call(); Object.assign(entry, { status: "ok", detail: describe(r), ms: performance.now() - t0 }); return r; }
      catch (e) { Object.assign(entry, { status: "failed", detail: e instanceof Error ? e.message : String(e), ms: performance.now() - t0 }); throw e; }
      finally { setSteps([...log]); setPrep({ ...prep, steps: [...log] }); }
    };
    const q = await doStep("Data quality", () => api.assessQuality(root.dataset_id), (r) => `${r.status} · ${r.n_issues} issue(s)`);
    setQuality(q);
    if (q.status === "FAIL") throw new Error("Data quality failed, so no causal analysis is run on this data.");
    if (incident) {
      prep.regime = await doStep("Regime comparison", () => api.assessRegime(root.dataset_id, {
        reference_start: base.start, reference_end: base.end, current_start: incident.start, current_end: incident.end }), (r) => r.report.status);
      setRegime(prep.regime);
    }
    let data: DatasetSummary = root;
    if (base.start !== 0 || base.end !== n) {
      data = await doStep("Baseline window", () => api.createWindow(root.dataset_id, base.start, base.end, "baseline"), (d) => `${d.row_count} rows`);
      addDataset(data);
      setQuality(await api.assessQuality(data.dataset_id));
    }
    prep.datasetId = data.dataset_id;
    setPrep({ ...prep, steps: [...log] });
    setTarget(data);
    await doStep("NeuroRoute: evaluate discovery configurations", () => route(data, exogenous).then(() => undefined), () => "candidates evaluated");
    setStep("method");
  });

  const approveAndRun = () => approve.run(async () => {
    if (!decision || !target) return;
    await api.acceptRoute(decision.decision_id, ack);
    const { run_id } = await api.startExecution({ dataset_id: target.dataset_id, treatment, outcome, routing_decision_id: decision.decision_id,
      setpoints_exogenous_confirmed: exogenous, single_regime_confirmed: single, temporal_continuity_confirmed: continuity });
    sessionStorage.setItem(LIVE_KEY, run_id);
    setRun(null);
    setLiveId(run_id);
    setStep("running");
  });

  const field = (label: string, value: string, set: (v: string) => void) =>
    <label className="field">{label}<input aria-label={label} value={value} onChange={(e) => set(e.target.value)} /></label>;
  const cols = root.columns;

  return (
    <div className="stack">
      <div className="page-head"><div>
        <div className="eyebrow">Investigation</div>
        <h1>{sc ? sc.title : root.label ?? "Investigate"}</h1>
        <p>{root.synthetic ? "Synthetic factory telemetry generated by Twinie's simulator. " : ""}{root.row_count.toLocaleString()} observations. Each step shows what Twinie will do next and waits for you before running discovery.</p>
      </div></div>
      <ol className="stepper" aria-label="Investigation progress" style={{ display: "flex", gap: 8, listStyle: "none", padding: 0, margin: 0, flexWrap: "wrap" }}>
        {STEPS.map(([k, label], i) => (
          <li key={k} aria-current={step === k ? "step" : undefined}
              className={`badge ${step === k ? "warning" : STEPS.findIndex(([x]) => x === step) > i ? "good" : ""}`}>{i + 1}. {label}</li>
        ))}
      </ol>

      {step === "question" && (
        <>
          <Panel title="1. What do you want to find out?">
            <div className="stack">
              {sc && <Callout tone="info" title="Suggested question">{sc.suggested_question.text} These are suggestions; change any of them.</Callout>}
              {!sc && <p className="muted" style={{ margin: 0 }}>Nothing is pre-filled for your own data: choose the variables yourself.</p>}
              <div className="grid cols-2">
                <label className="field">Outcome: what you want to explain
                  <select aria-label="Outcome variable" value={outcome} onChange={(e) => { setOutcome(e.target.value); if (e.target.value === treatment) setTreatment(""); }}>
                    <option value="">Select…</option>{cols.map((c) => <option key={c}>{c}</option>)}</select></label>
                <label className="field">Intervention candidate: what you might change
                  <select aria-label="Treatment variable" value={treatment} onChange={(e) => setTreatment(e.target.value)}>
                    <option value="">Select…</option>{cols.filter((c) => c !== outcome).map((c) => <option key={c}>{c}</option>)}</select></label>
              </div>
              <div className="grid cols-2">
                {field("Baseline start row", win.bs, (v) => setWin((x) => ({ ...x, bs: v })))}
                {field("Baseline end row (exclusive)", win.be, (v) => setWin((x) => ({ ...x, be: v })))}
              </div>
              <label className="check"><input type="checkbox" aria-label="Compare an incident window" checked={win.compare} onChange={(e) => setWin((x) => ({ ...x, compare: e.target.checked }))} />
                <span>Compare an incident window (regime and drift check)</span></label>
              {win.compare && <div className="grid cols-2">
                {field("Incident start row", win.is, (v) => setWin((x) => ({ ...x, is: v })))}
                {field("Incident end row (exclusive)", win.ie, (v) => setWin((x) => ({ ...x, ie: v })))}
              </div>}
              <p className="muted" style={{ margin: 0 }}>Baseline = the normal operating period. Incident = the period where behaviour changed. Discovery and estimation use the baseline only.</p>
              <ErrorText error={prepare.error} />
              {prepare.busy && <StepList steps={steps} />}
              <div className="row"><Button primary busy={prepare.busy} onClick={propose}>Check data and propose a method →</Button></div>
            </div>
          </Panel>
        </>
      )}

      {step === "method" && decision && (
        <>
          <Panel title="2. Choose the discovery method: your decision">
            <div className="stack">
              <p style={{ margin: 0 }}>NeuroRoute evaluated the available configurations for this data and the assumptions you have confirmed. Review it, then approve. Nothing runs until you do.</p>
              <RoutingInspector d={decision} />
              <label className="check"><input type="checkbox" aria-label="Setpoints are exogenous" checked={exogenous} onChange={async (e) => {
                setExogenous(e.target.checked);
                if (target) await route(target, e.target.checked).catch(() => undefined);
              }} /><span><code>machine_load_setpoint</code> and <code>coolant_setpoint</code> have no observed or latent causes. This is background knowledge, not a finding: it orients edges out of the setpoints, and those directions are not learned from the data.</span></label>
              {decision.selected?.enforce_setpoint_tiers && <label className="check"><input type="checkbox" aria-label="Acknowledge setpoint exogeneity" checked={ack} onChange={(e) => setAck(e.target.checked)} />
                <span>I acknowledge this assumption when discovery runs.</span></label>}
              <label className="check"><input type="checkbox" aria-label="Single regime confirmed" checked={single} onChange={(e) => setSingle(e.target.checked)} /><span>The baseline window is one operating regime (required to estimate an effect).</span></label>
              <label className="check"><input type="checkbox" aria-label="Temporal continuity confirmed" checked={continuity} onChange={(e) => setContinuity(e.target.checked)} /><span>Rows are consecutive in time.</span></label>
              <ErrorText error={approve.error} />
              <div className="row">
                <Button onClick={() => setStep("question")}>← Change the question</Button>
                <Button primary busy={approve.busy} disabled={decision.status !== "recommended" || !decision.selected || (Boolean(decision.selected.enforce_setpoint_tiers) && !ack)}
                        onClick={approveAndRun}>Approve this configuration and run</Button>
              </div>
              {decision.status !== "recommended" && <Callout tone="warning" title={`NeuroRoute: ${decision.status.replace("_", " ")}`}>{decision.missing_inputs.join(" ") || decision.support_reasons.join(" ")}</Callout>}
            </div>
          </Panel>
        </>
      )}

      {step === "running" && (
        <Panel title="3. Running the investigation">
          {live.rec ? <InvestigationPipeline rec={live.rec} title="Investigation pipeline" routingDecision={decision} />
            : <p className="muted">Waiting for the first stage from the engine…</p>}
          <ErrorText error={live.error ?? approve.error} />
          {(live.error || liveStatus === "FAILED") && <div className="row"><Button onClick={() => { setLiveId(null); setStep("method"); }}>← Back to the method</Button></div>}
        </Panel>
      )}

      {step === "results" && run && <Results run={run} root={root} onRestart={() => { setRun(null); setStep("question"); }} />}
    </div>
  );
}

function Results({ run, root, onRestart }: { run: InvestigationRun; root: DatasetSummary; onRestart: () => void }) {
  const { s, go } = useSession();
  const disc = run.discovery;
  const prep = s.prep;
  const [hyp, setHyp] = useState<HypothesisSet | null>(null);
  const [hypErr, setHypErr] = useState<string | null>(null);
  useEffect(() => {
    if (!disc || disc.report.status !== "SUCCESS") return;
    api.hypotheses({ dataset_id: disc.dataset_id, report_id: disc.report_id, outcome: run.outcome,
      identification_id: run.identification?.identification_id ?? null, estimate_id: run.estimate?.estimate_id ?? null })
      .then(setHyp).catch((e) => setHypErr(e instanceof Error ? e.message : String(e)));
  }, [run.run_id]);
  const abstained = run.abstentions.length > 0;
  return (
    <div className="stack">
      <Panel title="Investigation result">
        <div className="stack">
          <div className="row"><StatusBadge status={run.status} /><strong>{run.headline}</strong></div>
          {disc && <KV rows={[["Method used", `${disc.config.algorithm.toUpperCase()} with ${disc.config.ci_test}${disc.config.ci_test === "fisherz_power" ? " (power-aware Fisher-Z)" : ""}`],
            ["Background knowledge", disc.setpoint_exogeneity_assumed ? "setpoint exogeneity assumed (directions supplied, not learned)" : "none"],
            ["Data", `${root.label ?? root.dataset_id}${root.synthetic ? " · synthetic simulator data" : ""}`]]} />}
          {abstained && <Callout tone="warning" title="Not everything could be concluded">
            <List items={run.abstentions.map((a) => `${a.stage}: ${a.reason}`)} /></Callout>}
        </div>
      </Panel>

      {disc?.report.status === "SUCCESS" ? <GraphExplorer discovery={disc} allowPreview={false} /> : <Callout tone="warning" title="No graph">{disc?.report.reason ?? "Discovery did not run."}</Callout>}

      <Panel title="What could explain this incident?">
        <div className="stack" data-testid="hypotheses">
          {hypErr && <ErrorText error={hypErr} />}
          {hyp && <HypothesisView hyp={hyp} />}
        </div>
      </Panel>

      <Panel title={`Effect of ${run.treatment} on ${run.outcome}`}>
        <div className="stack">
          {run.identification ? <IdentificationView ident={run.identification.identification} /> : <p>Identification did not run.</p>}
          {run.estimate ? <><p className="muted">Model-based observational estimate under the stated assumptions. Contrast: {run.estimate.contrast}</p><EstimateView result={run.estimate} /></>
            : <Callout tone="abstain" title="No effect estimate">{run.stages.find((x) => x.stage === "estimation")?.summary ?? "Estimation did not run."} This is an abstention, not a zero effect.</Callout>}
        </div>
      </Panel>

      {root.source === "simulator" && <WhatIf datasetId={root.dataset_id} treatment={run.treatment} />}

      {prep?.regime && <Panel title="Drift and regime comparison">
        <div className="stack">
          <p style={{ margin: 0 }}>Baseline rows {prep.baseline.start}–{prep.baseline.end - 1} against incident rows {prep.incident?.start}–{(prep.incident?.end ?? 1) - 1}; the boundary is at observation {prep.incident?.start}.</p>
          <KV rows={prep.regime.report.distribution_changes.map((c) => [c.variable, `${c.severity} · ${c.shift_types.join(", ")}`])} />
          <p className="muted" style={{ margin: 0 }}>Drift shows that behaviour changed, not why. It does not prove a causal mechanism.</p>
          <div className="row"><Button onClick={() => go("drift")}>Open drift detail</Button></div>
        </div>
      </Panel>}

      {disc && <ProvenanceView dataset={root} discovery={disc} modelId={run.model_id ?? ""} identificationId={run.identification?.identification_id} estimateId={run.estimate?.estimate_id} />}

      <Panel title="Saved record">
        <div className="stack">
          <p style={{ margin: 0 }}>{run.investigation_id ? <>Saved as <code>{run.investigation_id}</code> with the dataset reference, seed, method, routing decision, graph and edge metadata, evidence and estimate. A replay reads this record; it does not regenerate telemetry.</> : "This run was not saved."}</p>
          <div className="row">
            <Button onClick={() => go("history")}>Open the report</Button>
            <Button onClick={() => go("experiments")}>Replay lab</Button>
            <Button onClick={() => go("memory")}>Causal memory</Button>
            <Button onClick={() => go("copilot")}>Ask the Copilot</Button>
            <Button onClick={onRestart}>Ask another question</Button>
          </div>
        </div>
      </Panel>
    </div>
  );
}

const RANGE: Record<string, [number, number]> = { coolant_setpoint: [5, 40], machine_load_setpoint: [0.1, 1] };

function WhatIf({ datasetId, treatment }: { datasetId: string; treatment: string }) {
  const controls = ["coolant_setpoint", "machine_load_setpoint"];
  const [control, setControl] = useState(controls.includes(treatment) ? treatment : "coolant_setpoint");
  const [value, setValue] = useState("");
  const [res, setRes] = useState<SimulationResult | null>(null);
  const act = useAction();
  const [lo, hi] = RANGE[control];
  const run = () => act.run(async () => {
    setRes(null);
    const v = Number(value);
    if (value.trim() === "" || !Number.isFinite(v)) throw new Error("Enter a number.");
    setRes(await api.simulate(datasetId, control, v));
  });
  return (
    <Panel title={`What if the ${control.replace("_", " ")} were changed?`}>
      <div className="stack" data-testid="whatif">
        <Callout tone="info" title="Simulator result">This reruns Twinie's synthetic simulator with the setting changed. It is not a real-world experiment, and it is separate from the observational estimate above.</Callout>
        <div className="grid cols-3">
          <label className="field">Control<select aria-label="What-if control" value={control} onChange={(e) => { setControl(e.target.value); setRes(null); }}>{controls.map((c) => <option key={c}>{c}</option>)}</select></label>
          <label className="field">New value (simulator range {lo}–{hi})<input aria-label="What-if value" value={value} onChange={(e) => setValue(e.target.value)} /></label>
          <div className="row" style={{ alignItems: "end" }}><Button primary busy={act.busy} onClick={run}>Run simulation</Button></div>
        </div>
        {act.error && <Callout tone="abstain" title="No result">{act.error} No value is shown for settings the simulator does not support.</Callout>}
        {res && <>
          <KV rows={[["Setting", `${res.control_variable}: ${fmt(res.baseline_control_value, 2)} → ${fmt(res.intervention_value, 2)}`],
            ["Mean temperature", `${fmt(res.baseline_metrics.mean_temperature, 2)} → ${fmt(res.intervention_metrics.mean_temperature, 2)} (${fmt(res.metric_deltas.mean_temperature.absolute_change, 2)})`],
            ["Failure rate", `${fmt(res.baseline_metrics.failure_rate, 3)} → ${fmt(res.intervention_metrics.failure_rate, 3)}`],
            ["Scope", `${res.n_observations} synthetic observations, seed ${res.seed}, averaged over the whole run including the incident`]]} />
          <List items={res.limitations} />
        </>}
      </div>
    </Panel>
  );
}

export function HypothesisView({ hyp }: { hyp: HypothesisSet }) {
  return (
    <>
      <p className="muted" style={{ margin: 0 }}>{hyp.method} Candidates to examine, not conclusions.</p>
      {hyp.hypotheses.length === 0 && <p>None of the candidate explanations apply to this dataset's variables.</p>}
      <div className="grid cols-2">{hyp.hypotheses.map((h) => (
        <div key={h.id} className="hyp-card" data-testid="hypothesis">
          <div className="row" style={{ justifyContent: "space-between" }}><h2>{h.title}</h2><StatusBadge status={h.status.replaceAll("_", " ")} /></div>
          <p style={{ margin: 0 }}>{h.explanation}</p>
          {h.supporting_evidence.length > 0 && <><div className="stat-label">Supporting evidence</div><List items={h.supporting_evidence} /></>}
          {h.contradicting_evidence.length > 0 && <><div className="stat-label">Contradicting evidence</div><List items={h.contradicting_evidence} /></>}
          {h.missing_evidence.length > 0 && <><div className="stat-label">Missing evidence</div><List items={h.missing_evidence} /></>}
          <p className="muted" style={{ margin: 0 }}>Next: {h.suggested_next_investigation}</p>
        </div>))}</div>
      {hyp.effect_context && <p className="muted">{hyp.effect_context}</p>}
      <List items={hyp.notes} />
    </>
  );
}
