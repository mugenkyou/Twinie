import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { Investigation, InvestigationSummary } from "../api/types";
import { EstimateView, IdentificationView, ProvenanceView } from "../components/Report";
import type { ReactNode } from "react";
import { Button, Callout, Empty, ErrorText, KV, Metric, Panel, StatusBadge, useAction } from "../components/ui";

const INTEGRITY: Record<Investigation["integrity"], { tone: "info" | "warning" | "critical"; text: ReactNode }> = {
  ok: { tone: "info", text: "The record matches the digest written when it was saved." },
  unverified: { tone: "warning", text: "Saved before integrity digests existed; Twinie cannot confirm the file is unmodified." },
  mismatch: { tone: "critical", text: "The file on disk was modified after it was saved. Do not rely on these values." },
};
import { GraphExplorer } from "./Graph";

export function InvestigationReport({ inv }: { inv: Investigation }) {
  return (
    <div className="stack" data-testid="investigation-report">
      <div className="page-head">
        <div>
          <div className="eyebrow">Investigation report</div>
          <h1>{inv.title}</h1>
          <p className="mono">{inv.investigation_id} · saved {new Date(inv.created_at).toLocaleString()}</p>
        </div>
      </div>
      <div data-testid="saved-record-banner">
        <Callout tone={INTEGRITY[inv.integrity].tone} title="Saved record: read-only historical snapshot, not a live analysis">
          <span>Values are exactly as computed at save time; nothing is re-run when you open it. The session artifacts it
            references may no longer exist. Integrity: <strong data-testid="integrity" style={{ display: "inline" }}>{inv.integrity}</strong>. {INTEGRITY[inv.integrity].text}</span>
        </Callout>
      </div>
      <div className="grid cols-4">
        <Metric accent label="Effect" value={<span className="mono" style={{ fontSize: 16 }}>{inv.treatment} → {inv.outcome}</span>} />
        <Metric label="Identification" value={<StatusBadge status={inv.identification.status} />} />
        <Metric label="Estimate" value={<StatusBadge status={inv.estimate?.estimate.status} />} sub={inv.estimate ? undefined : "no estimate was run"} />
        <Metric label="Dataset" value={<code>{inv.dataset?.label ?? inv.discovery.dataset_id}</code>} sub={inv.discovery.dataset_id} />
      </div>
      {inv.notes && <Callout tone="info" title="Notes">{inv.notes}</Callout>}
      <Panel title="Estimate">
        {inv.estimate ? <EstimateView result={inv.estimate} /> : <p className="muted" style={{ margin: 0 }}>No estimate was run for this investigation.</p>}
      </Panel>
      <Panel title="Identification"><IdentificationView ident={inv.identification} /></Panel>
      <ProvenanceView dataset={inv.dataset} discovery={inv.discovery} modelId={inv.model_id}
                      identificationId={inv.identification_id} estimateId={inv.estimate_id} />
      <div className="grid cols-2">
        <Panel title="Data quality at save time">
          {inv.data_quality ? <KV rows={[["Status", <StatusBadge status={inv.data_quality.status} />], ["Assessed on", <code>{inv.data_quality.dataset_id}</code>],
            ["Issues", inv.data_quality.issues.map((i) => i.message).join("; ") || "none"]]} /> : <p className="muted">Not assessed.</p>}
        </Panel>
        <Panel title="Regime at save time">
          {inv.regime ? <KV rows={[["Status", <StatusBadge status={inv.regime.report.status} />], ["Dataset", <code>{inv.regime.dataset_id}</code>],
            ["Windows", `[${inv.regime.reference_window.start}, ${inv.regime.reference_window.end}) vs [${inv.regime.current_window.start}, ${inv.regime.current_window.end})`]]} />
            : <p className="muted">Not assessed.</p>}
        </Panel>
      </div>
      <h2>Causal graph used</h2>
      <GraphExplorer discovery={inv.discovery} />
    </div>
  );
}

export function History({ openId, onOpen }: { openId: string | null; onOpen: (id: string | null) => void }) {
  const [list, setList] = useState<InvestigationSummary[] | null>(null);
  const [inv, setInv] = useState<Investigation | null>(null);
  const [q, setQ] = useState("");
  const load = useAction();

  useEffect(() => { load.run(async () => setList(await api.investigations())); }, []);
  useEffect(() => {
    setInv(null);
    if (openId) load.run(async () => setInv(await api.investigation(openId)));
  }, [openId]);

  const match = (i: InvestigationSummary) => !q.trim() || [i.title, i.treatment, i.outcome, i.dataset_id].join(" ").toLowerCase().includes(q.trim().toLowerCase());
  if (openId && !inv) {
    return (
      <>
        <Button onClick={() => onOpen(null)}>← All investigations</Button>
        <div style={{ marginTop: 12 }}>{load.error ? <ErrorText error={load.error} /> : <p className="muted" role="status">Loading investigation…</p>}</div>
      </>
    );
  }
  if (openId && inv) {
    return (
      <>
        <Button onClick={() => onOpen(null)}>← All investigations</Button>
        <div style={{ marginTop: 12 }}><InvestigationReport inv={inv} /></div>
      </>
    );
  }
  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Records</div>
          <h1>Investigation history</h1>
          <p>Saved investigations are read-only snapshots and survive API restarts. Live session artifacts (datasets, graphs) do not.</p>
        </div>
      </div>
      <ErrorText error={load.error} />
      {list && list.length > 0 && (
        <div className="row" style={{ marginBottom: 12 }}>
          <input aria-label="Search investigations" placeholder="Search title, variable or dataset" value={q} onChange={(e) => setQ(e.target.value)} style={{ minWidth: 260 }} />
          <span className="muted">{list.filter(match).length} of {list.length}</span>
        </div>
      )}
      <Panel>
        {!list && !load.error && <p className="muted" role="status">Loading investigations…</p>}
        {list && list.length === 0 && <Empty title="No investigations saved yet">Run an analysis and use “Save investigation” on the Results page.</Empty>}
        {list && list.length > 0 && (
          <div className="scroll-x"><table data-testid="history-table">
            <thead><tr><th>Title</th><th>Effect</th><th>Identification</th><th>Estimate</th><th>Config</th><th>Integrity</th><th>Dataset</th><th>Saved</th></tr></thead>
            <tbody>{list.filter(match).map((i) => (
              <tr key={i.investigation_id} className="clickable" onClick={() => onOpen(i.investigation_id)}>
                <td>{i.title}</td>
                <td className="mono">{i.treatment} → {i.outcome}</td>
                <td><StatusBadge status={i.identification_status} /></td>
                <td><StatusBadge status={i.estimate_status} /></td>
                <td className="mono">{i.ci_test}{i.setpoint_exogeneity_assumed ? " · exogenous setpoints ASSUMED" : ""}</td>
                <td className="mono">{i.integrity === "ok" ? "ok" : `⚠ ${i.integrity}`}</td>
                <td className="mono">{i.dataset_id}</td>
                <td className="muted">{new Date(i.created_at).toLocaleString()}</td>
              </tr>
            ))}</tbody>
          </table></div>
        )}
      </Panel>
    </>
  );
}
