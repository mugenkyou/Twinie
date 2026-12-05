import { useEffect, useState } from "react";
import { api } from "../api/client";
import { IdentificationView } from "../components/Report";
import { Button, Empty, ErrorText, ExogeneityBanner, Panel, StatusBadge, Stepper, useAction, type StepState } from "../components/ui";
import { Callout } from "../components/ui";
import { useSession } from "../state";

export function Intervention() {
  const { s, setIdentification, setEstimate, go } = useSession();
  const vars = s.discovery?.report.variables ?? [];
  const [treatment, setTreatment] = useState("");
  const [outcome, setOutcome] = useState("");
  const [target, setTarget] = useState("");
  const [baseline, setBaseline] = useState("");
  const [singleRegime, setSingleRegime] = useState(false);
  const [continuity, setContinuity] = useState(false);
  const [range, setRange] = useState<[number, number] | null>(null);
  const identify = useAction(), estimate = useAction();

  useEffect(() => {
    setRange(null);
    if (!treatment || !s.dataset) return;
    // Observed range, shown only to help the user pick values inside the data's support.
    let alive = true;
    api.preview(s.dataset.dataset_id, 1).then((p) => {
      const v = (p.series[treatment] ?? []).filter((x): x is number => x !== null);
      if (alive && v.length) setRange([Math.min(...v), Math.max(...v)]);
    }).catch(() => undefined);
    return () => { alive = false; };
  }, [treatment, s.dataset?.dataset_id]);

  if (!s.discovery || !s.model) return <Empty title="No causal model yet" action={<Button primary onClick={() => go("discovery")}>Go to Discovery</Button>}>Run causal discovery first.</Empty>;
  const ident = s.identification?.identification;
  const canEstimate = ident?.status === "IDENTIFIED" && target.trim() !== "" && Number.isFinite(Number(target))
    && (baseline.trim() === "" || Number.isFinite(Number(baseline)));

  const blocked = !!ident && ident.status !== "IDENTIFIED";
  const steps: { label: string; note?: string; state: StepState }[] = [
    { label: "Define", note: "treatment and outcome", state: treatment && outcome && treatment !== outcome ? "done" : "current" },
    { label: "Identify", note: "check the graph", state: ident ? "done" : treatment && outcome && treatment !== outcome ? "current" : "pending" },
    { label: "Estimate", note: "choose do(T = t)", state: blocked ? "blocked" : s.estimate ? "done" : ident ? "current" : "pending" },
    { label: "Results", note: "estimate or abstention", state: s.estimate ? "done" : blocked ? "current" : "pending" },
  ];
  const outside = range && target.trim() !== "" && Number.isFinite(Number(target)) && (Number(target) < range[0] || Number(target) > range[1]);
  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Analysis · 4</div>
          <h1>Intervention analysis</h1>
          <p>What would happen to an outcome if a variable were set to a value, do(T = t)? Twinie checks that the graph identifies the effect and estimates it only if it does.</p>
        </div>
      </div>
      <Stepper steps={steps} />
      <ExogeneityBanner active={s.discovery.setpoint_exogeneity_assumed} />
      <div className="grid cols-2" style={{ marginTop: 12 }}>
        <Panel title="Identification">
          <div className="stack">
            <div className="form-grid">
              <label className="field">Treatment
                <select aria-label="Treatment" value={treatment} onChange={(e) => {
                  const next = e.target.value;
                  setTreatment(next);
                  if (next && next === outcome) setOutcome("");
                }}>
                  <option value="">choose…</option>{vars.map((v) => <option key={v}>{v}</option>)}
                </select>
                {treatment && s.dataset && <span className="muted" style={{ fontWeight: 400 }}>{s.dataset.dtypes[treatment]}{s.dataset.missing[treatment] ? ` · ${s.dataset.missing[treatment]} missing` : ""}</span>}
              </label>
              <label className="field">Outcome
                <select aria-label="Outcome" value={outcome} onChange={(e) => setOutcome(e.target.value)}>
                  <option value="">choose…</option>{vars.filter((v) => v !== treatment).map((v) => <option key={v}>{v}</option>)}
                </select>
              </label>
            </div>
            <div className="row">
              <Button primary busy={identify.busy} disabled={!treatment || !outcome || treatment === outcome} onClick={() => identify.run(async () => setIdentification(
                await api.identify({ dataset_id: s.discovery!.dataset_id, report_id: s.discovery!.report_id, model_id: s.model!.model_id, treatment, outcome })))}>
                Run identification
              </Button>
            </div>
            <ErrorText error={identify.error} />
            {ident && <IdentificationView ident={ident} />}
          </div>
        </Panel>

        <Panel title="Estimation">
          <div className="stack">
            {!ident && <Empty title="Waiting for identification">Define a treatment and outcome, then run identification.</Empty>}
            {ident && ident.status !== "IDENTIFIED" && (
              <Callout tone="warning" title="Estimation is unavailable">The identifier returned {ident.status.replace(/_/g, " ")}, so no estimate is attempted.</Callout>
            )}
            {ident?.status === "IDENTIFIED" && (
              <>
                <div className="form-grid">
                  <label className="field">Target value do({ident.treatment} = …)<input aria-label="Target value" value={target} onChange={(e) => setTarget(e.target.value)} /></label>
                  <label className="field">Baseline value (blank = observed)<input aria-label="Baseline value" value={baseline} onChange={(e) => setBaseline(e.target.value)} /></label>
                </div>
                {range && <p className="muted" style={{ margin: 0 }}>Observed {ident.treatment} range in this window: <b>{range[0].toFixed(3)} to {range[1].toFixed(3)}</b>. Values outside the data's support make the estimator abstain.</p>}
                {outside && <Callout tone="warning" title="Target is outside the observed support">The estimator will likely abstain rather than extrapolate.</Callout>}
                <label className="check"><input type="checkbox" aria-label="Single regime confirmed" checked={singleRegime} onChange={(e) => setSingleRegime(e.target.checked)} />
                  <span>I confirm this window is a single operating regime (see the regime check on the Telemetry page)</span></label>
                <label className="check"><input type="checkbox" aria-label="Temporal continuity confirmed" checked={continuity} onChange={(e) => setContinuity(e.target.checked)} />
                  <span>I confirm rows are contiguous in time (needed for the block bootstrap)</span></label>
                <p className="muted" style={{ margin: 0 }}>These confirmations are recorded. Left unchecked, the estimator may abstain or record a weaker assumption.</p>
              </>
            )}
            <div className="row">
              <Button primary busy={estimate.busy} disabled={!canEstimate}
                      title={ident?.status !== "IDENTIFIED" ? "Only identified effects can be estimated" : undefined}
                      onClick={() => estimate.run(async () => {
                        const r = await api.estimate({
                          dataset_id: s.discovery!.dataset_id, report_id: s.discovery!.report_id, model_id: s.model!.model_id,
                          identification_id: s.identification!.identification_id, target_value: Number(target),
                          baseline_value: baseline.trim() === "" ? null : Number(baseline),
                          single_regime_confirmed: singleRegime, temporal_continuity_confirmed: continuity,
                        });
                        setEstimate(r);
                        go("results");
                      })}>Estimate causal effect</Button>
              {s.estimate && <span className="row"><StatusBadge status={s.estimate.estimate.status} /><Button onClick={() => go("results")}>View results →</Button></span>}
            </div>
            <ErrorText error={estimate.error} />
          </div>
        </Panel>
      </div>
    </>
  );
}
