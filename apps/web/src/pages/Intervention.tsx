import { useEffect, useState } from "react";
import { api } from "../api/client";
import { IdentificationView } from "../components/Report";
import { Button, Callout, ErrorText, ExogeneityBanner, Panel, StatusBadge, useAction } from "../components/ui";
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
    api.preview(s.dataset.dataset_id, 1).then((p) => {
      const v = (p.series[treatment] ?? []).filter((x): x is number => x !== null);
      if (v.length) setRange([Math.min(...v), Math.max(...v)]);
    }).catch(() => undefined);
  }, [treatment, s.dataset?.dataset_id]);

  if (!s.discovery || !s.model) return <Callout tone="info" title="No causal model yet">Run causal discovery first.</Callout>;
  const ident = s.identification?.identification;
  const canEstimate = ident?.status === "IDENTIFIED" && target.trim() !== "" && !Number.isNaN(Number(target));

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Intervention analysis</h1>
          <p>Ask what would happen to an outcome if a variable were set to a value: do(T = t). Twinie first checks whether the
            graph identifies the effect (PAG generalised adjustment criterion) and estimates it only if it does.</p>
        </div>
      </div>
      <ExogeneityBanner active={s.discovery.setpoint_exogeneity_assumed} />
      <div className="grid cols-2" style={{ marginTop: 12 }}>
        <Panel title="1 · Identification">
          <div className="stack">
            <div className="form-grid">
              <label className="field">Treatment
                <select aria-label="Treatment" value={treatment} onChange={(e) => setTreatment(e.target.value)}>
                  <option value="">choose…</option>{vars.map((v) => <option key={v}>{v}</option>)}
                </select>
              </label>
              <label className="field">Outcome
                <select aria-label="Outcome" value={outcome} onChange={(e) => setOutcome(e.target.value)}>
                  <option value="">choose…</option>{vars.filter((v) => v !== treatment).map((v) => <option key={v}>{v}</option>)}
                </select>
              </label>
            </div>
            <div className="row">
              <Button primary busy={identify.busy} disabled={!treatment || !outcome} onClick={() => identify.run(async () => setIdentification(
                await api.identify({ dataset_id: s.discovery!.dataset_id, report_id: s.discovery!.report_id, model_id: s.model!.model_id, treatment, outcome })))}>
                Run identification
              </Button>
            </div>
            <ErrorText error={identify.error} />
            {ident && <IdentificationView ident={ident} />}
          </div>
        </Panel>

        <Panel title="2 · Estimation">
          <div className="stack">
            {!ident && <p className="muted">Identify an effect first.</p>}
            {ident && ident.status !== "IDENTIFIED" && (
              <Callout tone="warning" title="Estimation is unavailable">The identifier returned {ident.status.replace(/_/g, " ")}, so no estimate is attempted.</Callout>
            )}
            {ident?.status === "IDENTIFIED" && (
              <>
                <div className="form-grid">
                  <label className="field">Target value do({ident.treatment} = …)<input aria-label="Target value" value={target} onChange={(e) => setTarget(e.target.value)} /></label>
                  <label className="field">Baseline value (blank = observed)<input aria-label="Baseline value" value={baseline} onChange={(e) => setBaseline(e.target.value)} /></label>
                </div>
                {range && <p className="muted">Observed {ident.treatment} range in this window: {range[0].toFixed(3)} to {range[1].toFixed(3)}. Values outside the data's support make the estimator abstain.</p>}
                <label className="check"><input type="checkbox" aria-label="Single regime confirmed" checked={singleRegime} onChange={(e) => setSingleRegime(e.target.checked)} />
                  <span>I confirm this window is a single operating regime (see the regime check on the Telemetry page)</span></label>
                <label className="check"><input type="checkbox" aria-label="Temporal continuity confirmed" checked={continuity} onChange={(e) => setContinuity(e.target.checked)} />
                  <span>I confirm rows are contiguous in time (needed for the block bootstrap)</span></label>
                <p className="muted">These confirmations are recorded. If they are left unchecked, the estimator may abstain or record a weaker assumption.</p>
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
