import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { ClaimView, Contradiction, MemoryContext } from "../api/types";
import { Button, Callout, ErrorText, List, Panel, StatusBadge, fmt, useAction } from "../components/ui";

const KIND: Record<Contradiction["kind"], string> = {
  genuine_disagreement: "Genuine disagreement",
  regime_difference: "Different operating regimes",
  assumption_difference: "Different assumptions",
  missing_information: "Cannot tell: missing information",
};

function ContradictionList({ items }: { items: Contradiction[] }) {
  if (!items.length) return <p className="muted">No contradictions recorded.</p>;
  return (
    <ul className="plain" data-testid="contradictions">
      {items.map((c) => (
        <li key={`${c.evidence_a}-${c.evidence_b}`}><b>{KIND[c.kind]}</b> · <span className="mono">{c.evidence_a} vs {c.evidence_b}</span><br />
          <span className="muted">{c.explanation}</span></li>
      ))}
    </ul>
  );
}

function ClaimDetail({ claim, onOpenInvestigation }: { claim: ClaimView; onOpenInvestigation: (id: string) => void }) {
  return (
    <div className="stack" data-testid="claim-detail">
      <p>{claim.status_reason}</p>
      {claim.warnings.length > 0 && <Callout tone="warning" title="Warnings"><List items={claim.warnings} /></Callout>}
      <div className="scroll-x"><table>
        <thead><tr><th>Evidence</th><th>Identification</th><th>Effect [CI]</th><th>Contrast</th><th>Config</th><th>Regime</th><th>Investigation</th></tr></thead>
        <tbody>{claim.evidence.map((e) => (
          <tr key={e.evidence_id}>
            <td className="mono">{e.evidence_id}{e.integrity === "mismatch" ? " ⚠ not counted" : ""}</td>
            <td><StatusBadge status={e.identification_status} /></td>
            <td className="mono">{e.estimate_status === "ESTIMATED" ? `${fmt(e.estimated_effect)} [${fmt(e.ci_lower)}, ${fmt(e.ci_upper)}]` : e.estimate_status ?? "not run"}</td>
            <td className="mono">{e.baseline_value ?? "—"} → {e.target_value ?? "—"}</td>
            <td className="mono">{e.ci_test ?? "—"}{e.setpoint_exogeneity_assumed ? " · exogenous setpoints ASSUMED" : ""}</td>
            <td className="mono">{e.regime.regime_label ?? "—"}{e.regime.synthetic ? " · synthetic" : ""}</td>
            <td><Button onClick={() => onOpenInvestigation(e.investigation_id)}>{e.investigation_id}</Button></td>
          </tr>
        ))}</tbody>
      </table></div>
      <h3>Status history</h3>
      <ol data-testid="claim-history">{claim.history.map((h, k) => (
        <li key={k}><span className="muted">{new Date(h.at).toLocaleString()}</span> · {h.from_status ?? "new"} → <b>{h.to_status}</b>: {h.reason}</li>
      ))}</ol>
      <h3>Contradictions</h3>
      <ContradictionList items={claim.contradictions} />
    </div>
  );
}

/** Advisory history shown next to a live result. Never changes the result itself. */
export function MemoryContextView({ ctx, onOpenInvestigation }: {
  ctx: MemoryContext | null | undefined; onOpenInvestigation?: (id: string) => void;
}) {
  if (!ctx) return null;
  if (ctx.error) return <div style={{ marginTop: 16 }}><Callout tone="info" title="Causal memory unavailable">{ctx.error} The analysis above is unaffected.</Callout></div>;
  const tone = ctx.contradictions_with_current.length ? "warning" : "info";
  const sources = new Map(ctx.claims.flatMap((claim) => claim.evidence).map((item) => [item.investigation_id, item]));
  return (
    <div style={{ marginTop: 16 }} data-testid="memory-context">
      <Callout tone={tone} title={`Causal memory: ${ctx.claims.length ? `${ctx.claims.length} earlier claim(s) on this question` : "no earlier findings on this question"}`}>
        <span>{ctx.note}</span>
        {ctx.claims.map((c) => <p key={c.claim_id}><StatusBadge status={c.status} /> {c.evidence.length} evidence record(s). {c.status_reason}</p>)}
        {onOpenInvestigation && sources.size > 0 && <ul>
          {[...sources.values()].map((source) => <li key={source.investigation_id}>
            <Button onClick={() => onOpenInvestigation(source.investigation_id)}>Open {source.investigation_id}</Button>
            {" · "}<time dateTime={source.created_at}>{new Date(source.created_at).toLocaleString()}</time>
          </li>)}
        </ul>}
        {ctx.claims.length > 0 && <ContradictionList items={ctx.contradictions_with_current} />}
        {ctx.warnings.length > 0 && <List items={ctx.warnings} />}
      </Callout>
    </div>
  );
}

export function Memory({ onOpenInvestigation }: { onOpenInvestigation: (id: string) => void }) {
  const [treatment, setTreatment] = useState("");
  const [outcome, setOutcome] = useState("");
  const [claims, setClaims] = useState<ClaimView[] | null>(null);
  const [contradictions, setContradictions] = useState<Contradiction[] | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const load = useAction();
  const search = () => load.run(async () => {
    const [found, all] = await Promise.all([api.memoryClaims({ treatment: treatment.trim(), outcome: outcome.trim() }), api.memoryContradictions()]);
    setClaims(found.claims);
    setContradictions(all);
  });
  useEffect(() => { search(); }, []);

  return (
    <div className="stack">
      <div className="page-head" style={{ marginBottom: 4 }}>
        <div>
          <div className="eyebrow">Records</div>
          <h1>Causal memory</h1>
          <p>Claims built from saved investigations. Advisory only: memory never changes a graph, configuration, identification or estimate.
            Findings from other operating regimes are flagged, never discarded.</p>
        </div>
      </div>
      <Panel>
        <div className="row">
          <label className="field">Treatment<input aria-label="Memory treatment" value={treatment} onChange={(e) => setTreatment(e.target.value)} /></label>
          <label className="field">Outcome<input aria-label="Memory outcome" value={outcome} onChange={(e) => setOutcome(e.target.value)} /></label>
          <div style={{ alignSelf: "flex-end" }}><Button primary busy={load.busy} onClick={search}>Search memory</Button></div>
        </div>
      </Panel>
      <ErrorText error={load.error} />
      <Panel title="Claims">
        {!claims && !load.error && <p className="muted" role="status">Loading causal memory…</p>}
        {claims && claims.length === 0 && <p className="muted">No claims match. Claims appear after you save an investigation.</p>}
        {claims && claims.length > 0 && (
          <div className="scroll-x"><table data-testid="claims-table">
            <thead><tr><th>Claim</th><th>Status</th><th>Directions</th><th>Evidence</th><th>Warnings</th></tr></thead>
            <tbody>{claims.map((c) => (
              <tr key={c.claim_id} className="clickable" onClick={() => setOpen(open === c.claim_id ? null : c.claim_id)}>
                <td className="mono">{c.treatment} → {c.outcome}</td>
                <td><StatusBadge status={c.status} /></td>
                <td className="mono">{c.directions.join(", ") || "—"}</td>
                <td>{c.evidence_ids.length}{c.excluded_evidence_ids.length ? ` (+${c.excluded_evidence_ids.length} excluded)` : ""}</td>
                <td>{c.warnings.length || "—"}</td>
              </tr>
            ))}</tbody>
          </table></div>
        )}
      </Panel>
      {claims?.filter((c) => c.claim_id === open).map((c) => (
        <Panel key={c.claim_id} title={`${c.treatment} → ${c.outcome}`}><ClaimDetail claim={c} onOpenInvestigation={onOpenInvestigation} /></Panel>
      ))}
      <Panel title="All contradictions">
        {contradictions ? <ContradictionList items={contradictions} /> : !load.error && <p className="muted">Loading contradictions…</p>}
      </Panel>
    </div>
  );
}
