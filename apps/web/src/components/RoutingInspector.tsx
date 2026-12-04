import type { DiscoveryConfig, RouteDecision } from "../api/types";
import { Disclosure, List } from "./ui";
import { RoutingGraph } from "./RoutingGraph";

const cfgText = (c: DiscoveryConfig | null) => (c ? `${c.algorithm} / ${c.ci_test}${c.enforce_setpoint_tiers ? " + setpoint tiers" : ""}, ${c.max_samples} rows, α=${c.alpha}` : "none");

/** Read-only view of one routing decision: what the existing adaptive router saw, ranked and rejected. It computes nothing itself. */
export function RoutingInspector({ d }: { d: RouteDecision }) {
  const fixed = d.fixed_router_selected;
  const diff = fixed && d.selected
    ? (Object.keys(d.selected) as (keyof DiscoveryConfig)[]).filter((k) => JSON.stringify(d.selected![k]) !== JSON.stringify(fixed[k])) : [];
  const ranked = [...d.candidates].sort((a, b) => (a.rank ?? 99) - (b.rank ?? 99));
  const last = d.outcomes[d.outcomes.length - 1];
  return (
    <div className="stack" data-testid="routing-inspector">
      <RoutingGraph d={d} />
      <p>
        <b>Recommended:</b> <span className="mono">{cfgText(d.selected)}</span>{" "}
        <span className="muted">· router {d.router}{d.adaptive ? " (adaptive)" : ""} · decision <span className="mono">{d.decision_id}</span></span>
      </p>
      <p className="muted" data-testid="routing-support">
        {d.sufficiently_supported ? "Documented evaluation evidence applies to this data and its regime is verified."
          : `Not sufficiently supported: ${d.support_reasons.join("; ") || "no reason recorded"}.`}
      </p>
      <Disclosure title="Why this configuration" open count={d.rationale.length}><List items={d.rationale} /></Disclosure>
      <Disclosure title="All candidates, in the router's order" count={ranked.length} open>
        <div className="table-wrap"><table data-testid="routing-candidates">
          <thead><tr><th>Rank</th><th>Candidate</th><th>Eligible</th><th>Evidence applies</th><th>Why</th></tr></thead>
          <tbody>{ranked.map((c) => (
            <tr key={c.key} data-selected={c.key === d.selected_candidate}>
              <td>{c.rank ?? "—"}</td><td className="mono">{c.label}{c.key === d.selected_candidate ? " ★" : ""}</td>
              <td>{c.eligible ? "yes" : "no"}</td><td>{c.evidence_applies ? "yes" : "no"}</td><td>{c.reasons.join(" ") || "Selected."}</td>
            </tr>))}</tbody>
        </table></div>
        <p className="muted">{d.score_note}</p>
      </Disclosure>
      {d.rejected.length > 0 && <Disclosure title="Rejected before ranking" count={d.rejected.length}>
        <List items={d.rejected.map((r) => `${r.config}: ${r.reason}`)} /></Disclosure>}
      <Disclosure title="Compared with the fixed baseline router">
        {!fixed ? <p className="muted">The fixed router made no recommendation for this data.</p>
          : diff.length === 0 ? <p>The adaptive and fixed routers chose the same configuration.</p>
          : <><p>The routers disagree on: <span className="mono">{diff.join(", ")}</span>.</p>
              <p className="muted">Fixed baseline: <span className="mono">{cfgText(fixed)}</span></p></>}
      </Disclosure>
      <Disclosure title="Inputs the router saw"><pre className="mono" style={{ maxHeight: 220, overflow: "auto" }}>{JSON.stringify(d.inputs, null, 2)}</pre></Disclosure>
      {d.assumptions.length > 0 && <Disclosure title="Assumptions" count={d.assumptions.length}><List items={d.assumptions} /></Disclosure>}
      {d.warnings.length > 0 && <Disclosure title="Warnings" count={d.warnings.length} open><List items={d.warnings} /></Disclosure>}
      <Disclosure title="Historical memory used (context only)">
        {d.memory.error ? <p className="muted">Unavailable: {d.memory.error}</p> : d.memory.claims.length === 0 ? <p className="muted">No earlier findings on these variables.</p>
          : <List items={d.memory.claims.map((c) => `${c.treatment} → ${c.outcome}: ${c.status}, ${c.evidence} record(s)`)} />}
      </Disclosure>
      <p className="muted" data-testid="routing-after">
        {d.accepted ? `Accepted ${d.acceptances.length}×.` : "Not accepted yet."}{" "}
        {last ? `Last outcome: discovery ${last.discovery_status}, ${last.edges} edges, ${last.followed ? "the recommended configuration was used" : "a different configuration was used"}.` : "No discovery has used this decision yet."}
      </p>
    </div>
  );
}
