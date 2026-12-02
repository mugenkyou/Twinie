import { useState } from "react";
import type { Edge, Endpoint } from "../api/types";

export type EdgeClass = "definite" | "bidirected" | "uncertain" | "undirected";

/** Classify an edge from its two endpoint marks exactly as the engine reported them. */
export function edgeClass(e: Edge): EdgeClass {
  const m = [e.source_endpoint, e.target_endpoint];
  if (m.includes("CIRCLE")) return "uncertain";
  if (m[0] === "ARROW" && m[1] === "ARROW") return "bidirected";
  if (m.includes("ARROW")) return "definite"; // one TAIL, one ARROW
  return "undirected";
}

/** What one endpoint mark asserts about `node` relative to `other`. */
export function markMeaning(node: string, other: string, mark: Endpoint, algorithm: string): string {
  if (mark === "ARROW") return `${node} is not an ancestor of ${other} (${node} does not cause ${other}).`;
  if (mark === "CIRCLE") return `Undetermined: the data cannot tell whether ${node} is an ancestor of ${other}.`;
  return algorithm === "pc"
    ? `Tail at ${node} (CPDAG): read together with the other end.`
    : `${node} is an ancestor of ${other} (a cause, possibly indirect).`;
}

export function edgeSummary(e: Edge, algorithm: string): string {
  const [a, b] = e.source_endpoint === "ARROW" && e.target_endpoint === "TAIL" ? [e.target, e.source] : [e.source, e.target];
  switch (edgeClass(e)) {
    case "definite":
      return algorithm === "pc"
        ? `${a} → ${b}: directed in the CPDAG, under PC's causal-sufficiency assumption.`
        : `${a} → ${b}: definite direction. ${a} causes ${b}, possibly indirectly. A latent common cause of the pair is not excluded unless the edge is visible.`;
    case "bidirected":
      return `${e.source} ↔ ${e.target}: neither causes the other; a latent common cause is implied.`;
    case "undirected":
      return `${e.source} — ${e.target}: adjacent, orientation not determined.`;
    default:
      if (e.source_endpoint === "CIRCLE" && e.target_endpoint === "CIRCLE")
        return `${e.source} o-o ${e.target}: adjacent; no orientation could be determined.`;
      return `${e.notation}: uncertain orientation. Not a causal claim; at least one endpoint is undetermined.`;
  }
}

const COLORS: Record<EdgeClass, string> = {
  definite: "var(--edge-definite)", bidirected: "var(--edge-bidirected)",
  uncertain: "var(--edge-uncertain)", undirected: "var(--edge-other)",
};
const DASH: Record<EdgeClass, string | undefined> = { definite: undefined, bidirected: "9 5", uncertain: "4 4", undirected: "1 4" };

const W = 860, H = 540, NH = 30;
const nodeW = (name: string) => Math.max(70, name.length * 7.4 + 22);

function layout(vars: string[]): Record<string, { x: number; y: number }> {
  const pos: Record<string, { x: number; y: number }> = {};
  vars.forEach((v, i) => {
    const t = (2 * Math.PI * i) / vars.length - Math.PI / 2;
    pos[v] = { x: W / 2 + 315 * Math.cos(t), y: H / 2 + 205 * Math.sin(t) };
  });
  return pos;
}

/** Point where the segment from (x,y) toward (tx,ty) leaves the node rectangle. */
function exitPoint(x: number, y: number, tx: number, ty: number, w: number) {
  const dx = tx - x, dy = ty - y;
  const s = Math.min(dx ? (w / 2 + 4) / Math.abs(dx) : Infinity, dy ? (NH / 2 + 4) / Math.abs(dy) : Infinity);
  return { x: x + dx * s, y: y + dy * s, ux: dx / Math.hypot(dx, dy), uy: dy / Math.hypot(dx, dy) };
}

function Mark({ mark, x, y, ux, uy, color }: { mark: Endpoint; x: number; y: number; ux: number; uy: number; color: string }) {
  if (mark === "ARROW") {
    // arrowhead pointing into the node (direction -u from the node boundary point)
    const bx = x + ux * 12, by = y + uy * 12, px = -uy * 5.5, py = ux * 5.5;
    return <polygon data-mark="ARROW" points={`${x},${y} ${bx + px},${by + py} ${bx - px},${by - py}`} fill={color} />;
  }
  if (mark === "CIRCLE")
    return <circle data-mark="CIRCLE" cx={x + ux * 6} cy={y + uy * 6} r={5} fill="var(--surface-1)" stroke={color} strokeWidth={2} />;
  return null; // TAIL: no glyph
}

export function PagGraph({ variables, edges, algorithm, selectedNode, selectedEdge, onSelectNode, onSelectEdge }: {
  variables: string[]; edges: Edge[]; algorithm: string;
  selectedNode: string | null; selectedEdge: number | null;
  onSelectNode: (v: string | null) => void; onSelectEdge: (i: number | null) => void;
}) {
  const pos = layout(variables);
  const [hover, setHover] = useState<{ x: number; y: number; text: string } | null>(null);
  const incident = (e: Edge) => !selectedNode || e.source === selectedNode || e.target === selectedNode;

  return (
    <div className="graph-wrap">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Causal graph: ${variables.length} variables, ${edges.length} edges`}
           onClick={() => { onSelectNode(null); onSelectEdge(null); }}>
        {edges.map((e, i) => {
          const a = pos[e.source], b = pos[e.target];
          if (!a || !b) return null;
          const cls = edgeClass(e);
          const p = exitPoint(a.x, a.y, b.x, b.y, nodeW(e.source));
          const q = exitPoint(b.x, b.y, a.x, a.y, nodeW(e.target));
          const on = incident(e) && (selectedEdge === null || selectedEdge === i);
          const color = COLORS[cls];
          return (
            <g key={i} data-testid="pag-edge" data-class={cls} data-notation={e.notation} opacity={on ? 1 : 0.18}
               style={{ cursor: "pointer" }}
               onClick={(ev) => { ev.stopPropagation(); onSelectEdge(i); }}
               onMouseMove={(ev) => {
                 const r = (ev.currentTarget.ownerSVGElement as SVGSVGElement).getBoundingClientRect();
                 setHover({ x: ev.clientX - r.left + 12, y: ev.clientY - r.top + 12, text: `${e.notation} · ${cls}` });
               }}
               onMouseLeave={() => setHover(null)}>
              <line x1={p.x} y1={p.y} x2={q.x} y2={q.y} stroke="transparent" strokeWidth={14} />
              <line x1={p.x + p.ux * (e.source_endpoint === "TAIL" ? 0 : 10)} y1={p.y + p.uy * (e.source_endpoint === "TAIL" ? 0 : 10)}
                    x2={q.x + q.ux * (e.target_endpoint === "TAIL" ? 0 : 10)} y2={q.y + q.uy * (e.target_endpoint === "TAIL" ? 0 : 10)}
                    stroke={color} strokeWidth={selectedEdge === i ? 3.5 : 2} strokeDasharray={DASH[cls]} strokeLinecap="round" />
              <Mark mark={e.source_endpoint} x={p.x} y={p.y} ux={p.ux} uy={p.uy} color={color} />
              <Mark mark={e.target_endpoint} x={q.x} y={q.y} ux={q.ux} uy={q.uy} color={color} />
            </g>
          );
        })}
        {variables.map((v) => {
          const { x, y } = pos[v];
          const w = nodeW(v);
          const sel = selectedNode === v;
          return (
            <g key={v} data-testid="pag-node" role="button" tabIndex={0} aria-pressed={sel} aria-label={`Variable ${v}`}
               style={{ cursor: "pointer" }}
               onClick={(ev) => { ev.stopPropagation(); onSelectEdge(null); onSelectNode(sel ? null : v); }}
               onKeyDown={(ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); onSelectNode(sel ? null : v); } }}>
              <rect x={x - w / 2} y={y - NH / 2} width={w} height={NH} rx={8} fill={sel ? "#0f2a38" : "var(--surface-3)"}
                    stroke={sel ? "var(--accent)" : "var(--border)"} strokeWidth={sel ? 2 : 1} />
              <text x={x} y={y + 4.5} textAnchor="middle" fill="var(--text-primary)" fontSize={12.5} fontFamily="var(--mono)">{v}</text>
            </g>
          );
        })}
      </svg>
      {hover && <div className="tooltip" style={{ left: hover.x, top: hover.y }}>{hover.text}</div>}
      <div className="legend" aria-label="Edge legend">
        <LegendItem cls="definite" label={algorithm === "pc" ? "directed (CPDAG)" : "definite  -->"} glyph="arrow" />
        <LegendItem cls="uncertain" label="uncertain  o->  o-o" glyph="circle" />
        <LegendItem cls="bidirected" label="latent common cause  <->" glyph="arrow" />
        <LegendItem cls="undirected" label="undirected  ---" glyph="none" />
      </div>
    </div>
  );
}

function LegendItem({ cls, label, glyph }: { cls: EdgeClass; label: string; glyph: "arrow" | "circle" | "none" }) {
  const c = COLORS[cls];
  return (
    <span>
      <svg width="40" height="12" aria-hidden>
        <line x1="2" y1="6" x2={glyph === "none" ? 38 : 28} y2="6" stroke={c} strokeWidth="2" strokeDasharray={DASH[cls]} />
        {glyph === "arrow" && <polygon points="38,6 28,1.5 28,10.5" fill={c} />}
        {glyph === "circle" && <circle cx="33" cy="6" r="4.5" fill="var(--surface-1)" stroke={c} strokeWidth="2" />}
      </svg>
      <span className="mono">{label}</span>
    </span>
  );
}
