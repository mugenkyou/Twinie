import { useState } from "react";
import type { RouteDecision, RoutingCandidate } from "../api/types";
import { Disclosure, List } from "./ui";

type State = "done" | "stopped" | "waiting" | "none";
const NW = 176, NH = 50, GX = 236, GY = 64;
const cut = (s: string, n: number) => (s.length > n ? `${s.slice(0, n - 1)}…` : s);
const cfg = (c: RoutingCandidate["config"] | null | undefined) =>
  c ? `${c.algorithm} / ${c.ci_test}${c.enforce_setpoint_tiers ? " + setpoint tiers" : ""}, ${c.max_samples} rows` : "none";
const val = (v: unknown) => (v == null ? "—" : typeof v === "object" ? JSON.stringify(v) : String(v));

interface Node { id: string; col: number; row: number; title: string; sub: string; state: State; kind: "stage" | "ok" | "rejected" | "lower" | "selected"; cand?: RoutingCandidate }

/** The routing graph: how the adaptive router evaluated this dataset. Every node is read from the decision the backend
 *  returned; nothing is scored, ranked or filtered here. It is not the execution DAG and not the causal graph. */
export function RoutingGraph({ d }: { d: RouteDecision }) {
  const recommended = d.status === "recommended";
  const ranked = [...d.candidates].sort((a, b) => (a.rank ?? 99) - (b.rank ?? 99));
  const lastOutcome = d.outcomes?.[d.outcomes.length - 1];
  const inp = d.inputs as Record<string, unknown>;
  const nodes: Node[] = [];
  nodes.push({ id: "inputs", col: 0, row: 0, title: "Observable data", sub: `${val(inp.n_rows)} rows · quality ${val(inp.data_quality_status)}`, state: "done", kind: "stage" });
  nodes.push({ id: "gates", col: 1, row: 0, title: "Eligibility gates", state: recommended ? "done" : "stopped", kind: "stage",
    sub: recommended ? "passed" : d.status === "needs_input" ? "needs input" : "stopped here" });
  ranked.forEach((c, i) => nodes.push({ id: `c:${c.key}`, col: 2, row: i, cand: c, state: "done",
    title: cut(c.label, 30), sub: c.key === d.selected_candidate ? `★ rank ${c.rank} · selected` : c.eligible ? `eligible · rank ${c.rank ?? "—"}` : `✕ ${cut(c.reasons[0] ?? "rejected", 30)}`,
    kind: c.key === d.selected_candidate ? "selected" : c.eligible ? "lower" : "rejected" }));
  nodes.push({ id: "ranking", col: 3, row: 0, title: "Rule-based ranking", sub: recommended ? "sort key, not a score" : "not reached", state: recommended ? "done" : "none", kind: "stage" });
  nodes.push({ id: "decision", col: 4, row: 0, title: "Recommendation", sub: recommended ? cut(cfg(d.selected), 32) : "none", state: recommended ? "done" : "none", kind: "stage" });
  nodes.push({ id: "approval", col: 5, row: 0, title: "Human approval", state: !recommended ? "none" : d.accepted ? "done" : "waiting", kind: "stage",
    sub: !recommended ? "not reached" : d.accepted ? "accepted" : "waiting for you" });
  nodes.push({ id: "discovery", col: 6, row: 0, title: "Discovery", state: lastOutcome ? "done" : "none", kind: "stage",
    sub: lastOutcome ? `${lastOutcome.discovery_status} · ${lastOutcome.edges} edges` : "not run with this decision" });

  const rows = Math.max(1, ranked.length), H = (rows - 1) * GY + NH + 40, W = 6 * GX + NW + 20;
  const pos = (n: Node) => ({ x: 10 + n.col * GX, y: 20 + (n.col === 2 ? n.row * GY : ((rows - 1) * GY) / 2) });
  const by = Object.fromEntries(nodes.map((n) => [n.id, n]));
  const edges: [string, string][] = [["inputs", "gates"]];
  if (recommended) ranked.forEach((c) => { edges.push(["gates", `c:${c.key}`]); if (c.eligible) edges.push([`c:${c.key}`, "ranking"]); });
  if (recommended) edges.push(["ranking", "decision"], ["decision", "approval"]);
  if (recommended && d.accepted) edges.push(["approval", "discovery"]);
  const onPath = (f: string, t: string) => recommended && (["inputs>gates", "gates>c:" + d.selected_candidate, "c:" + d.selected_candidate + ">ranking", "ranking>decision", "decision>approval"].includes(`${f}>${t}`)
    || (f === "approval" && d.accepted));
  const [sel, setSel] = useState(recommended ? "decision" : "gates");
  const node = by[sel] ?? by.gates;

  return (
    <div className="rg" data-testid="routing-graph">
      <h3>Routing graph</h3>
      <p className="muted">How Twinie's adaptive router evaluated this dataset, from left to right. This shows one routing decision only: it is not the
        execution workflow and not a causal graph. The router is deterministic and rule-based ({d.router}); it is not a neural network, and the ranking is
        not a probability or confidence score.</p>
      <div className="rg-scroll">
        <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="group" aria-label="Routing decision stages and candidates">
          <defs><marker id="rg-a" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0L8 4L0 8z" fill="#6b6d64" /></marker></defs>
          <line className="rg-boundary" x1={10 + 5 * GX - 30} x2={10 + 5 * GX - 30} y1={4} y2={H - 4} />
          <text className="rg-boundary-label" x={10 + 5 * GX - 24} y={14}>Human decision boundary</text>
          {edges.map(([f, t]) => {
            const a = pos(by[f]), b = pos(by[t]), x1 = a.x + NW, y1 = a.y + NH / 2, x2 = b.x, y2 = b.y + NH / 2, m = (x1 + x2) / 2;
            return <path key={`${f}>${t}`} data-edge={`${f}>${t}`} className={onPath(f, t) ? "rg-edge on" : "rg-edge"} d={`M${x1} ${y1} C${m} ${y1} ${m} ${y2} ${x2 - 2} ${y2}`} markerEnd="url(#rg-a)" />;
          })}
          {nodes.map((n) => {
            const p = pos(n), full = n.cand ? `${n.cand.label}: ${n.cand.reasons.join(" ") || "selected"}` : `${n.title}: ${n.sub}`;
            return (
              <g key={n.id} transform={`translate(${p.x},${p.y})`} tabIndex={0} role="button" aria-pressed={sel === n.id} data-testid={`rg-node-${n.id}`}
                data-kind={n.kind} data-state={n.state} aria-label={`${n.title}: ${n.sub}`} onClick={() => setSel(n.id)}
                onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setSel(n.id); } }}>
                <title>{full}</title>
                <rect className={`rg-node ${n.kind} ${n.state}${sel === n.id ? " sel" : ""}`} width={NW} height={NH} rx={6} />
                <text className="rg-t" x={10} y={21}>{n.title}</text>
                <text className="rg-s" x={10} y={39}>{n.sub}</text>
              </g>
            );
          })}
        </svg>
      </div>
      <div className="rg-detail" data-testid="routing-node-detail" aria-live="polite">{detail(sel, node, d)}</div>
      <Disclosure title="Raw routing decision (technical)"><pre className="mono" style={{ maxHeight: 260, overflow: "auto" }}>{JSON.stringify(d, null, 2)}</pre></Disclosure>
    </div>
  );
}

function detail(id: string, n: Node, d: RouteDecision) {
  const inp = d.inputs as Record<string, unknown>;
  if (n.cand) {
    const c = n.cand, ev = c.evidence_applies ? c.evidence : null;
    return (<><h4>{c.label}</h4>
      <p>{c.key === d.selected_candidate ? "Selected." : c.eligible ? `Eligible but ranked ${c.rank}.` : "Rejected before ranking."} <span className="mono">{cfg(c.config)}</span></p>
      {c.reasons.length > 0 && <><b>Why</b><List items={c.reasons} /></>}
      <b>Evidence</b>
      {ev ? <p>Documented synthetic evaluation applies: {val(ev.recovered)} of {val(ev.of)} identifiable effects recovered, {val(ev.nonnull_false_identifications)} non-null
        false identifications, {val(ev.gated_false_claims)} gated false claims. <span className="muted">{val(ev.source)}</span></p>
        : <p className="muted">{c.evidence ? "Evidence exists for this configuration, but it does not apply to this dataset." : "No documented evaluation evidence for this configuration."}</p>}
      <b>Assumptions it needs</b><List items={c.assumptions} empty="No extra assumptions." /></>);
  }
  switch (id) {
    case "inputs": return (<><h4>Observable data and confirmed assumptions</h4>
      <p>The router reads only these, never simulator ground truth.</p>
      <List items={Object.entries(inp).filter(([k]) => k !== "columns" && k !== "previous_outcomes").map(([k, v]) => `${k.replace(/_/g, " ")}: ${val(v)}`)} />
      <p className="muted">{Array.isArray(inp.columns) ? `${inp.columns.length} columns · ` : ""}{Array.isArray(inp.previous_outcomes) ? `${inp.previous_outcomes.length} earlier routing outcome(s) for identical data` : ""}</p></>);
    case "gates": return (<><h4>Eligibility gates</h4>
      <p>Data quality, regime fit, and the rows and failure events discovery needs. Then each configuration is checked against the assumptions you confirmed and its documented safety record.</p>
      {d.status !== "recommended" && <><b>Stopped because</b><List items={d.rationale} /></>}
      {d.missing_inputs.length > 0 && <><b>Missing inputs</b><List items={d.missing_inputs} /></>}
      {d.status === "recommended" && <p>All gates passed; {d.candidates.filter((c) => c.eligible).length} of {d.candidates.length} configurations are eligible, {d.candidates.filter((c) => !c.eligible).length} rejected.</p>}</>);
    case "ranking": return (<><h4>Rule-based ranking</h4><p>{d.score_note}</p>
      <List items={[...d.candidates].filter((c) => c.eligible).sort((a, b) => (a.rank ?? 99) - (b.rank ?? 99)).map((c) => `${c.rank}. ${c.label}${c.rank !== 1 ? ` — ${c.reasons[0] ?? ""}` : ""}`)} empty="No eligible configuration." /></>);
    case "decision": return (<><h4>Recommendation</h4>
      <p className="mono">{cfg(d.selected)}</p>
      <p>Router <span className="mono">{d.router}</span>{d.adaptive ? " · adaptive rules, no trained model" : ""} · decision <span className="mono">{d.decision_id}</span></p>
      <p>{d.sufficiently_supported ? "Documented evaluation evidence applies to this data and its regime is verified." : `Not sufficiently supported: ${d.support_reasons.join("; ") || "none recorded"}.`}</p>
      <List items={d.rationale} />
      {d.assumptions.length > 0 && <><b>Assumptions</b><List items={d.assumptions} /></>}
      {d.limitations.length > 0 && <><b>Limitations</b><List items={d.limitations} /></>}</>);
    case "approval": return (<><h4>Human approval</h4>
      <p>{d.status !== "recommended" ? "Nothing to approve: no configuration was recommended." : d.accepted ? `Accepted ${d.acceptances.length}×.` : "Waiting. Discovery does not use this recommendation until you accept it."}</p>
      {d.assumptions_to_confirm.length > 0 && <><b>Assumptions you must confirm</b><List items={d.assumptions_to_confirm} /></>}
      <p className="muted">Routing is advisory. It never overrides identification or abstention.</p></>);
    default: return (<><h4>Discovery</h4>
      <p>{d.outcomes.length ? d.outcomes.map((o) => `${o.discovery_status}, ${o.edges} edges, ${o.followed ? "recommended configuration used" : "a different configuration used"}`).join(" · ") : "No discovery has used this decision yet."}</p>
      <p className="muted">Estimation pathway after discovery: {d.estimation_pathway ?? "none"}.</p></>);
  }
}
