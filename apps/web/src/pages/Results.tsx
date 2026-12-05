import { useEffect, useState } from "react";
import { api } from "../api/client";
import { EstimateView, IdentificationView, ProvenanceView } from "../components/Report";
import { MemoryContextView } from "./Memory";
import { Button, Disclosure, Empty, ErrorText, ExogeneityBanner, Panel, StatusBadge, toast, useAction } from "../components/ui";
import { useSession } from "../state";

export function Results({ onOpenInvestigation }: { onOpenInvestigation: (id: string) => void }) {
  const { s, go } = useSession();
  const [title, setTitle] = useState("");
  const [notes, setNotes] = useState("");
  const [saved, setSaved] = useState<string | null>(null);
  const save = useAction();
  const id = s.identification;
  useEffect(() => { setSaved(null); }, [id?.identification_id, s.estimate?.estimate_id]);
  if (!s.discovery || !s.model || !id) return <Empty title="No results yet" action={<Button primary onClick={() => go("intervention")}>Go to Intervention</Button>}>Run identification on the Intervention page first.</Empty>;
  const i = id.identification;

  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Analysis · 5</div>
          <h1>Results</h1>
          <p className="row"><span className="mono">{i.treatment} → {i.outcome}</span> <StatusBadge status={i.status} />
            {s.estimate ? <StatusBadge status={s.estimate.estimate.status} /> : <span className="badge neutral">– not estimated</span>}</p>
        </div>
      </div>
      <div style={{ marginBottom: 16 }}><ExogeneityBanner active={s.discovery.setpoint_exogeneity_assumed} /></div>
      <div className="main-side">
        <Panel title={s.estimate ? "Effect estimate" : "Outcome"}>
          {s.estimate ? <EstimateView result={s.estimate} allowCounterfactual /> : (
            <div className="stack">
              {i.status !== "IDENTIFIED"
                ? <div className="callout abstain" data-testid="identification-abstention"><strong>Twinie did not estimate this effect</strong>It abstained at <b>identification</b>: the graph does not support a valid adjustment set, so no estimate was attempted. This is an abstention, not an error and not a zero effect.</div>
                : <p className="muted">The effect is identified; run the estimator on the Intervention page.</p>}
              <IdentificationView ident={i} />
            </div>
          )}
        </Panel>
        <Panel title="Save investigation">
          <div className="stack">
            <label className="field">Title<input aria-label="Investigation title" value={title} onChange={(e) => setTitle(e.target.value)} placeholder={`${i.treatment} → ${i.outcome}`} /></label>
            <label className="field">Notes<textarea aria-label="Investigation notes" rows={4} value={notes} onChange={(e) => setNotes(e.target.value)} /></label>
            <Button primary busy={save.busy} onClick={() => save.run(async () => {
              const inv = await api.saveInvestigation({
                title: title.trim() || `${i.treatment} → ${i.outcome}`, dataset_id: s.discovery!.dataset_id, report_id: s.discovery!.report_id,
                model_id: s.model!.model_id, identification_id: id.identification_id, estimate_id: s.estimate?.estimate_id ?? null,
                notes: notes.trim() || null,
              });
              setSaved(inv.investigation_id);
              toast("Investigation saved");
            })}>Save investigation</Button>
            <ErrorText error={save.error} />
            {saved && <p>Saved as <code>{saved}</code>. <Button onClick={() => onOpenInvestigation(saved)}>Open report</Button></p>}
            <p className="muted" style={{ margin: 0 }}>Saves a snapshot of configuration, graph, identification and estimate. Raw telemetry is not copied.</p>
          </div>
        </Panel>
      </div>
      <div className="stack" style={{ marginTop: 16 }}>
      {s.estimate && <Disclosure title="Identification behind this estimate"><IdentificationView ident={i} /></Disclosure>}
      <MemoryContextView ctx={s.estimate?.memory_context ?? id.memory_context} onOpenInvestigation={onOpenInvestigation} />
      <ProvenanceView dataset={s.datasets.find((d) => d.dataset_id === s.discovery!.dataset_id) ?? null} discovery={s.discovery}
                        modelId={s.model.model_id} identificationId={id.identification_id} estimateId={s.estimate?.estimate_id} />
      </div>
    </>
  );
}
