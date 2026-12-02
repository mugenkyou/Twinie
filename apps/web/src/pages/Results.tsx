import { useState } from "react";
import { api } from "../api/client";
import { EstimateView, IdentificationView, ProvenanceView } from "../components/Report";
import { MemoryContextView } from "./Memory";
import { Button, Callout, ErrorText, ExogeneityBanner, Panel, useAction } from "../components/ui";
import { useSession } from "../state";

export function Results({ onOpenInvestigation }: { onOpenInvestigation: (id: string) => void }) {
  const { s } = useSession();
  const [title, setTitle] = useState("");
  const [notes, setNotes] = useState("");
  const [saved, setSaved] = useState<string | null>(null);
  const save = useAction();
  const id = s.identification;
  if (!s.discovery || !s.model || !id) return <Callout tone="info" title="No results yet">Run identification on the Intervention page first.</Callout>;
  const i = id.identification;

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Results</h1>
          <p className="mono">{i.treatment} → {i.outcome}</p>
        </div>
      </div>
      <div style={{ marginBottom: 16 }}><ExogeneityBanner active={s.discovery.setpoint_exogeneity_assumed} /></div>
      <div className="grid cols-3">
        <Panel title={s.estimate ? "Effect estimate" : "Outcome"} className="span-2">
          {s.estimate ? <EstimateView result={s.estimate} /> : (
            <div className="stack">
              {i.status !== "IDENTIFIED"
                ? <p data-testid="identification-abstention">Twinie abstained at <b>identification</b>: no estimate was attempted.</p>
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
            })}>Save investigation</Button>
            <ErrorText error={save.error} />
            {saved && <p>Saved as <code>{saved}</code>. <Button onClick={() => onOpenInvestigation(saved)}>Open report</Button></p>}
            <p className="muted">A snapshot of the dataset metadata, configuration, graph, SCM, identification and estimate is written to disk.
              Raw telemetry is not copied.</p>
          </div>
        </Panel>
      </div>
      {s.estimate && <Panel title="Identification behind this estimate" className=""><IdentificationView ident={i} /></Panel>}
      <MemoryContextView ctx={s.estimate?.memory_context ?? id.memory_context} />
      <div style={{ marginTop: 16 }}>
        <ProvenanceView dataset={s.datasets.find((d) => d.dataset_id === s.discovery!.dataset_id) ?? null} discovery={s.discovery}
                        modelId={s.model.model_id} identificationId={id.identification_id} estimateId={s.estimate?.estimate_id} />
      </div>
    </>
  );
}
