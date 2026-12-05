import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { ConditionalSlope, DatasetSummary, InvestigationRun, InvestigationRunSummary } from "../api/types";
import { InvestigationPipeline, useExecution } from "../components/InvestigationPipeline";
import { RoutingInspector } from "../components/RoutingInspector";
import { PagGraph } from "../components/PagGraph";
import { EstimateView, IdentificationView } from "../components/Report";
import { Button, Callout, ErrorText, ExogeneityBanner, KV, List, Panel, StatusBadge, fmt, useAction } from "../components/ui";
import { MemoryContextView } from "./Memory";
import { useSession } from "../state";

const STAGE_LABEL: Record<string, string> = {
  dataset: "Dataset", quality: "Data quality", regime: "Operating regime", routing: "NeuroRoute selection",
  discovery: "Causal discovery", model: "PAG → partial SCM", identification: "Identification", estimation: "Estimation",
  diagnostics: "Conditional slope diagnostic", simulation: "Intervention simulation", memory: "Historical memory", persistence: "Saved",
};

export function Investigate({ onOpenInvestigation }: { onOpenInvestigation?: (id: string) => void }) {
  const { s, go, selectDataset, setDiscovery, setIdentification, setEstimate, setActiveRunId, setActiveInvestigationId } = useSession();
  const [datasets, setDatasets] = useState<DatasetSummary[]>(s.datasets);
  const [datasetId, setDatasetId] = useState(s.dataset?.dataset_id ?? "");
  const [treatment, setTreatment] = useState("");
  const [outcome, setOutcome] = useState("");
  const [exogenous, setExogenous] = useState(false);
  const [singleRegime, setSingleRegime] = useState(false);
  const [continuity, setContinuity] = useState(false);
  const [ack, setAck] = useState(false);
  const [run, setRun] = useState<InvestigationRun | null>(null);
  const [pastRun, setPastRun] = useState<InvestigationRun | null>(null);
  const [history, setHistory] = useState<InvestigationRunSummary[]>([]);
  const act = useAction();
  const load = useAction();
  // A run in progress survives a page refresh: its id is kept for the tab and the server holds the real record.
  const [liveId, setLiveId] = useState<string | null>(() => sessionStorage.getItem("twinie.liveRun"));
  const live = useExecution(liveId);
  const liveStatus = live.rec?.overall_status;

  useEffect(() => {
    let alive = true;
    load.run(async () => {
      const list = await api.datasets();
      if (alive) setDatasets(list);
    });
    return () => { alive = false; };
  }, []);
  const ds = datasets.find((d) => d.dataset_id === datasetId) ?? null;
  const refreshHistory = (id: string) => api.investigationRuns(id).then(setHistory).catch(() => setHistory([]));
  useEffect(() => { if (datasetId) refreshHistory(datasetId); else setHistory([]); }, [datasetId]);

  const request = (routing_decision_id: string | null) => ({
    dataset_id: datasetId, treatment, outcome, routing_decision_id, setpoints_exogenous_confirmed: exogenous,
    single_regime_confirmed: singleRegime, temporal_continuity_confirmed: continuity,
  });
  const begin = async (decisionId: string | null) => {
    const { run_id } = await api.startExecution(request(decisionId));
    sessionStorage.setItem("twinie.liveRun", run_id);
    setRun(null);
    setLiveId(run_id);
  };
  // When the live run reaches a terminal state, load the saved result it produced.
  useEffect(() => {
    if (!liveId) return;
    if (live.error) {
      sessionStorage.removeItem("twinie.liveRun");
      return;
    }
    if (!liveStatus || liveStatus === "RUNNING") return;
    sessionStorage.removeItem("twinie.liveRun");
    api.investigationRun(liveId).then((r) => {
      act.setError(null);
      setRun(r);
      refreshHistory(r.dataset_id);
    }).catch((err) => { act.setError(err instanceof Error ? err.message : String(err)); });
  }, [liveId, liveStatus, live.error]);
  // A finished run for the selected dataset also feeds the Causal graph, Intervention and Results pages.
  useEffect(() => {
    const d = run?.discovery;
    if (!run || !d || d.report.status !== "SUCCESS" || run.dataset_id !== s.dataset?.dataset_id) return;
    api.buildModel(d.dataset_id, d.report_id).then((m) => {
      setDiscovery(d, m);
      if (run.identification) setIdentification(run.identification);
      if (run.estimate) setEstimate(run.estimate);
    }).catch(() => undefined);
  }, [run?.run_id]);
  useEffect(() => {
    const activeRun = pastRun?.run_id ?? run?.run_id ?? liveId ?? null;
    setActiveRunId(activeRun);
    if (run?.investigation_id) setActiveInvestigationId(run.investigation_id);
  }, [run?.run_id, run?.investigation_id, pastRun?.run_id, liveId]);

  const running = liveStatus === "RUNNING";
  const start = () => act.run(async () => { setAck(false); await begin(null); });
  const acceptAndRun = (decisionId: string) => act.run(async () => {
    await api.acceptRoute(decisionId, ack);
    await begin(decisionId);
  });

  if (!load.busy && datasets.length === 0)
    return <Callout tone="info" title="No telemetry loaded">Load sample data or upload a CSV to begin. <Button onClick={() => go("telemetry")}>Open Telemetry</Button></Callout>;

  const ready = datasetId && treatment && outcome && treatment !== outcome;
  const tiers = Boolean(run?.routing?.selected?.enforce_setpoint_tiers);
  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Workspace</div>
          <h1>Investigate</h1>
          <p>One causal question, run through every stage: quality, regime, routing, discovery, identification, estimation,
            diagnostics and historical memory. Twinie stops and says why whenever a stage cannot support a conclusion.</p>
        </div>
      </div>

      <div className="investigate-guide" role="note">
        <b>One question, one traceable answer</b>
        <span>Choose what you would change (treatment) and what you would measure (outcome). Twinie checks the data, asks you to accept its method, then shows an estimate or why it cannot answer.</span>
        <span className="muted">For the synthetic sample, try <code>coolant_setpoint</code> → <code>temperature</code>. A relationship in the data alone does not establish causation.</span>
      </div>

      <Panel title="Question">
        <div className="grid cols-3">
          <label className="field">Dataset
            <select aria-label="Dataset" value={datasetId} onChange={(e) => {
              const nextId = e.target.value;
              const nextDs = datasets.find((d) => d.dataset_id === nextId) ?? null;
              setDatasetId(nextId);
              if (nextDs) selectDataset(nextDs);
              if (!nextDs || !nextDs.columns.includes(treatment)) setTreatment("");
              if (!nextDs || !nextDs.columns.includes(outcome)) setOutcome("");
              setAck(false);
              setRun(null); setPastRun(null);
            }}>
              <option value="">Select…</option>
              {datasets.map((d) => <option key={d.dataset_id} value={d.dataset_id}>{d.label ?? d.dataset_id} ({d.row_count} rows)</option>)}
            </select>
          </label>
          <label className="field">Treatment
            <select aria-label="Treatment" value={treatment} onChange={(e) => {
              const nextT = e.target.value;
              setTreatment(nextT);
              if (nextT && nextT === outcome) setOutcome("");
            }} disabled={!ds}>
              <option value="">Select…</option>
              {ds?.columns.map((c) => <option key={c}>{c}</option>)}
            </select>
          </label>
          <label className="field">Outcome
            <select aria-label="Outcome" value={outcome} onChange={(e) => setOutcome(e.target.value)} disabled={!ds}>
              <option value="">Select…</option>
              {ds?.columns.filter((c) => c !== treatment).map((c) => <option key={c}>{c}</option>)}
            </select>
          </label>
        </div>
        {ds?.columns.includes("coolant_setpoint") && ds.columns.includes("temperature") &&
          <div className="row" style={{ marginTop: 10 }}><Button onClick={() => { setTreatment("coolant_setpoint"); setOutcome("temperature"); }}>Use example question</Button>
            <span className="muted">Fills the question only; review the confirmations below yourself.</span></div>}
        <div className="stack" style={{ marginTop: 12 }}>
          <p className="muted" style={{ margin: 0 }}>Confirm only what you know about this dataset. These are assumptions, not findings; Twinie records your choices with the result.</p>
          <label className="check"><input type="checkbox" aria-label="Setpoints exogenous" checked={exogenous} onChange={(e) => setExogenous(e.target.checked)} />
            <span>Setpoints have no observed or latent causes in this plant (lets routing consider setpoint tiers)</span></label>
          <label className="check"><input type="checkbox" aria-label="Single regime confirmed" checked={singleRegime} onChange={(e) => setSingleRegime(e.target.checked)} />
            <span>This data is one operating regime (required by the estimator)</span></label>
          <label className="check"><input type="checkbox" aria-label="Temporal continuity confirmed" checked={continuity} onChange={(e) => setContinuity(e.target.checked)} />
            <span>Rows are consecutive in time (enables the block bootstrap)</span></label>
          <div className="row">
            <Button primary busy={act.busy || running} disabled={!ready} onClick={start}>Run investigation</Button>
            {running && <span className="muted" role="status">Running. Progress below is reported by the server as each stage finishes.</span>}
          </div>
          <ErrorText error={act.error} />
        </div>
      </Panel>

      {live.rec && (running || !run) && <InvestigationPipeline rec={live.rec} mode="live" title="Live execution" />}
      {live.error && <ErrorText error={live.error} />}
      {run && <RunView run={run} onOpenInvestigation={onOpenInvestigation}
        acceptance={{ ack, setAck, tiers, busy: act.busy, onAccept: acceptAndRun }} />}

      <Panel title="Earlier investigations of this dataset">
        {history.length === 0 ? <p className="muted">None yet.</p> : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>When</th><th>Question</th><th>Status</th><th>Headline</th><th>Integrity</th><th /></tr></thead>
              <tbody>
                {history.map((h) => (
                  <tr key={h.run_id}>
                    <td>{h.created_at.slice(0, 19).replace("T", " ")}</td>
                    <td className="mono">{h.treatment} → {h.outcome}</td>
                    <td><StatusBadge status={h.status} /></td>
                    <td>{h.headline}</td>
                    <td>{h.integrity ?? "—"}</td>
                    <td><Button disabled={act.busy} onClick={() => act.run(async () => setPastRun(await api.investigationRun(h.run_id)))}>Open</Button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {pastRun?.dataset_id === datasetId && <>
          <Callout title="Earlier run · read-only">
            <div>{pastRun.run_id} · <time dateTime={pastRun.created_at}>{new Date(pastRun.created_at).toLocaleString()}</time></div>
            <div className="row" style={{ marginTop: 8 }}>
              {pastRun.investigation_id && onOpenInvestigation && <Button onClick={() => onOpenInvestigation(pastRun.investigation_id!)}>Open saved report</Button>}
              <Button onClick={() => setPastRun(null)}>Close earlier run</Button>
            </div>
          </Callout>
          <RunView key={pastRun.run_id} run={pastRun} onOpenInvestigation={onOpenInvestigation} />
        </>}
      </Panel>
    </>
  );
}

function RunView({ run, acceptance, onOpenInvestigation }: {
  run: InvestigationRun;
  acceptance?: { ack: boolean; setAck: (v: boolean) => void; tiers: boolean; busy: boolean; onAccept: (decisionId: string) => void };
  onOpenInvestigation?: (id: string) => void;
}) {
  const [node, setNode] = useState<string | null>(null);
  const [edge, setEdge] = useState<number | null>(null);
  const d = run.routing;
  const rep = run.discovery?.report;
  return (
    <div className="stack" style={{ marginTop: 16 }} data-testid="investigation-run">
      <Callout tone={run.status === "completed" ? "info" : run.status === "failed" ? "critical" : "warning"}
               title={<><StatusBadge status={run.status} /> {run.treatment} → {run.outcome}</>}>
        <span data-testid="run-headline">{run.headline}</span>
      </Callout>
      <ExogeneityBanner active={run.setpoint_exogeneity_assumed} />

      <Panel title="Pipeline">
        <ol className="plain" data-testid="stages">
          {run.stages.map((st) => (
            <li key={st.stage} data-stage={st.stage} style={{ marginBottom: 6 }}>
              <StatusBadge status={run.status === "needs_acceptance" && st.status === "skipped" ? "waiting" : st.status} /> <b>{STAGE_LABEL[st.stage] ?? st.stage}</b> <span className="muted">· {st.summary}</span>
            </li>
          ))}
        </ol>
      </Panel>
      {run.execution && (
        <InvestigationPipeline rec={run.execution} mode="persisted" routingDecision={run.routing} title="Execution record" />
      )}

      {run.status === "needs_acceptance" && d && acceptance && (
        <Panel title="Accept the routing recommendation">
          <div className="stack">
            <p>Recommended: <code>{d.selected_candidate}</code> ({d.selected?.algorithm} / {d.selected?.ci_test}, {d.selected?.max_samples} rows).{" "}
              {d.sufficiently_supported ? "Sufficiently supported by evaluation evidence that applies to this data."
                : "NOT sufficiently supported: no evaluation evidence applies to this data."}</p>
            <div><h3>Rationale</h3><List items={d.rationale} /></div>
            <div><h3>Assumptions you accept</h3><List items={d.assumptions} /></div>
            {d.limitations.length > 0 && <div><h3>Limitations</h3><List items={d.limitations} /></div>}
            {acceptance.tiers && (
              <label className="row"><input type="checkbox" aria-label="Acknowledge setpoint exogeneity for this run" checked={acceptance.ack} onChange={(e) => acceptance.setAck(e.target.checked)} />
                I accept that setpoints are treated as exogenous (setpoint tiers) in this analysis</label>
            )}
            <div className="row">
              <Button primary busy={acceptance.busy} disabled={acceptance.tiers && !acceptance.ack} onClick={() => acceptance.onAccept(d.decision_id)}>Accept recommendation and run</Button>
            </div>
          </div>
        </Panel>
      )}

      <div className="grid cols-3">
        <Panel title="Data">
          <KV rows={[
            ["Dataset", <code>{run.dataset.dataset_id}</code>],
            ["Source", `${run.dataset.source}${run.dataset.synthetic ? " (synthetic)" : ""}`],
            ["Rows", run.dataset.row_count],
            ["Quality", <StatusBadge status={run.quality?.status} />],
            ["Regime fit", run.regime ? run.regime.fit.verdict.replace(/_/g, " ") : "—"],
          ]} />
          {run.regime && <p className="muted">{run.regime.fit.reason}</p>}
        </Panel>
        <Panel title="Routing">
          {d ? <KV rows={[
            ["Decision", <code>{d.decision_id}</code>],
            ["Status", <StatusBadge status={d.status} />],
            ["Configuration", d.selected ? `${d.selected.algorithm} / ${d.selected.ci_test}, ${d.selected.max_samples} rows` : "—"],
            ["Supported", d.sufficiently_supported ? "yes" : "no"],
            ["Accepted", d.accepted ? "yes" : "no"],
          ]} /> : <p className="muted">Not reached.</p>}
        </Panel>
        <Panel title="Graph uncertainty">
          {run.graph_uncertainty ? (
            <>
              <KV rows={[
                ["Edges", run.graph_uncertainty.edges],
                ["Definite -->", run.graph_uncertainty.definite_directed],
                ["Unresolved endpoints", run.graph_uncertainty.with_unresolved_endpoints],
                ["Bidirected <->", run.graph_uncertainty.bidirected],
              ]} />
              <p className="muted">{run.graph_uncertainty.note}</p>
            </>
          ) : <p className="muted">No graph.</p>}
        </Panel>
      </div>
      {d && <Panel title="Routing inspector"><RoutingInspector d={d} /></Panel>}

      {rep && rep.status === "SUCCESS" && (
        <Panel title="Causal graph (PAG)">
          <p className="muted">Causal PAG: relationships inferred from the telemetry, with unresolved endpoints kept as circles. It is separate from the execution workflow and from the routing graph.</p>
          <PagGraph variables={rep.variables} edges={rep.edges} algorithm={rep.algorithm} selectedNode={node} selectedEdge={edge}
                    onSelectNode={setNode} onSelectEdge={setEdge} />
          <p className="muted">Solid arrows are definite. Circles are orientations the data could not resolve; they are not
            established mechanisms.</p>
        </Panel>
      )}

      {run.identification && (
        <div className="grid cols-2">
          <Panel title="Identification"><IdentificationView ident={run.identification.identification} /></Panel>
          <Panel title="Effect">
            {run.estimate ? (
              <>
                <p className="muted">Contrast: {run.estimate.contrast}</p>
                <EstimateView result={run.estimate} />
              </>
            ) : <p data-testid="no-estimate">Not estimated: {run.stages.find((x) => x.stage === "estimation")?.summary}</p>}
          </Panel>
        </div>
      )}

      {run.diagnostics?.conditional_slope && <SlopeView d={run.diagnostics.conditional_slope} />}

      <Panel title="Historical evidence (from earlier saved investigations, not this run)">
        <MemoryContextView ctx={run.memory_context} onOpenInvestigation={onOpenInvestigation} />
        {!run.memory_context && <p className="muted">Memory was not consulted because the run stopped before identification.</p>}
      </Panel>

      <div className="grid cols-2">
        <Panel title="Assumptions in this result"><List items={run.assumptions} /></Panel>
        <Panel title="Limitations"><List items={run.limitations} /></Panel>
      </div>
      {run.abstentions.length > 0 && (
        <Panel title="Abstentions">
          <List items={run.abstentions.map((a) => `${STAGE_LABEL[a.stage] ?? a.stage}: ${a.reason}`)} />
        </Panel>
      )}
      <Panel title="Provenance">
        <KV rows={[
          ["Run", <code>{run.run_id ?? "not saved"}</code>],
          ["Saved investigation", run.investigation_id ? <code>{run.investigation_id}</code> : "—"],
          ["Integrity", run.integrity ?? "—"],
          ["Report / model", run.discovery ? <code>{run.discovery.report_id} / {run.model_id ?? "—"}</code> : "—"],
          ["Workflow", run.workflow],
          ["Created", run.created_at],
        ]} />
        {run.persistence.errors.length > 0 && <Callout tone="critical" title="Not fully saved"><List items={run.persistence.errors} /></Callout>}
      </Panel>
    </div>
  );
}

function SlopeView({ d }: { d: ConditionalSlope }) {
  return (
    <Panel title="Conditional slope across operating windows">
      <div className="stack" data-testid="slope-diagnostic">
        <p className="mono">{d.model}</p>
        <p className="muted">Windows from {d.windows_from === "regime_check" ? "the regime check" : "your request"} on <code>{d.source_dataset_id}</code>;
          controls from {d.controls_from}.</p>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Window</th><th>Status</th><th>Rows</th><th>β</th><th>95% interval</th><th>Block</th><th>Notes</th></tr></thead>
            <tbody>
              {d.windows.map((w) => (
                <tr key={w.label}>
                  <td>{w.label}</td><td><StatusBadge status={w.status} /></td><td>{w.n_rows}</td><td>{fmt(w.beta)}</td>
                  <td>{w.ci ? `[${fmt(w.ci[0])}, ${fmt(w.ci[1])}]` : "—"}</td><td>{w.block_length ?? "—"}</td>
                  <td>{w.reasons.join(" ") || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {d.comparisons.map((c) => (
          <div key={c.window}>
            <p><StatusBadge status={c.verdict} /> {c.window} vs {c.reference}: difference {fmt(c.difference)}
              {c.ci && ` (95% interval ${fmt(c.ci[0])} to ${fmt(c.ci[1])})`}</p>
            {c.warnings.map((w, i) => <Callout key={i} tone="warning" title="Interpret with care">{w}</Callout>)}
          </div>
        ))}
        <Callout tone="info" title="What this does and does not show">{d.interpretation}</Callout>
      </div>
    </Panel>
  );
}
