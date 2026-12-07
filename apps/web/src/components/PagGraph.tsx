import { useEffect, useRef, useState } from "react";
import type { Edge, EdgeOrientation, Endpoint } from "../api/types";

export type EdgeClass = "definite" | "bidirected" | "uncertain" | "undirected";

/** Classify an edge from its two endpoint marks exactly as the engine reported them. */
export function edgeClass(e: Edge): EdgeClass {
  const m = [e.source_endpoint, e.target_endpoint];
  if (m.includes("CIRCLE")) return "uncertain";
  if (m[0] === "ARROW" && m[1] === "ARROW") return "bidirected";
  if (m.includes("ARROW")) return "definite"; // one TAIL, one ARROW
  return "undirected";
}

/** Orientation provenance for an edge, matched by its node pair (the report lists them in the same order). */
export function orientationFor(e: Edge, orientations?: EdgeOrientation[]): EdgeOrientation | undefined {
  return orientations?.find((o) => o.source === e.source && o.target === e.target);
}

const BK_NOTE = "Background knowledge supplied at least one mark of this edge (setpoints assumed exogenous). It was not learned from the data.";

/** What one endpoint mark asserts about `node` relative to `other`. */
export function markMeaning(node: string, other: string, mark: Endpoint, algorithm: string, supplied = false): string {
  const suffix = supplied ? " This mark is supplied by background knowledge." : "";
  if (mark === "ARROW") return `${node} is not an ancestor of ${other}.${suffix}`;
  if (mark === "CIRCLE") return `Undetermined: the data cannot tell whether ${node} is an ancestor of ${other}.`;
  return (algorithm === "pc"
    ? `Tail at ${node} (CPDAG): read together with the other end.`
    : `${node} is an ancestor of ${other} under the stated assumptions (possibly indirect).`) + suffix;
}

export function edgeSummary(e: Edge, algorithm: string, o?: EdgeOrientation): string {
  const [a, b] = e.source_endpoint === "ARROW" && e.target_endpoint === "TAIL" ? [e.target, e.source] : [e.source, e.target];
  const bk = o?.orientation_source === "background_knowledge" ? ` ${BK_NOTE}` : "";
  switch (edgeClass(e)) {
    case "definite":
      return (algorithm === "pc"
        ? `${a} → ${b}: directed in the CPDAG, under PC's causal-sufficiency assumption.`
        : `${a} → ${b}: definite direction. The algorithm reports ${a} as an ancestor of ${b} (possibly indirect). This does not establish a direct causal effect, and a latent common cause is not excluded.`) + bk;
    case "bidirected":
      return `${e.source} ↔ ${e.target}: neither is reported as an ancestor of the other; a latent common cause is implied.`;
    case "undirected":
      return `${e.source} — ${e.target}: adjacent, orientation not determined.`;
    default:
      if (e.source_endpoint === "CIRCLE" && e.target_endpoint === "CIRCLE")
        return `${e.source} o-o ${e.target}: adjacent; no orientation could be determined. Not a causal claim.`;
      return `${e.notation}: uncertain orientation. Not a causal claim; at least one endpoint is undetermined.${bk}`;
  }
}

const COLORS: Record<EdgeClass, string> = {
  definite: "var(--edge-definite)", bidirected: "var(--edge-bidirected)",
  uncertain: "var(--edge-uncertain)", undirected: "var(--edge-other)",
};
const DASH: Record<EdgeClass, string | undefined> = { definite: undefined, bidirected: "9 5", uncertain: "4 4", undirected: "1 4" };

const W = 960, H = 600, NH = 32;
const nodeW = (name: string) => Math.max(76, name.length * 7.6 + 24);
type Pos = Record<string, { x: number; y: number }>;

function layout(vars: string[]): Pos {
  const pos: Pos = {};
  vars.forEach((v, i) => {
    const t = (2 * Math.PI * i) / vars.length - Math.PI / 2;
    pos[v] = { x: W / 2 + 350 * Math.cos(t), y: H / 2 + 220 * Math.sin(t) };
  });
  return pos;
}

/** Point where the segment from (x,y) toward (tx,ty) leaves the node rectangle. */
function exitPoint(x: number, y: number, tx: number, ty: number, w: number) {
  const dx = tx - x, dy = ty - y;
  const dist = Math.hypot(dx, dy);
  if (dist === 0) return { x, y, ux: 1, uy: 0 };
  const s = Math.min(dx ? (w / 2 + 4) / Math.abs(dx) : Infinity, dy ? (NH / 2 + 4) / Math.abs(dy) : Infinity);
  return { x: x + dx * s, y: y + dy * s, ux: dx / dist, uy: dy / dist };
}

function Mark({ mark, x, y, ux, uy, color }: { mark: Endpoint; x: number; y: number; ux: number; uy: number; color: string }) {
  if (mark === "ARROW") {
    const bx = x + ux * 12, by = y + uy * 12, px = -uy * 5.5, py = ux * 5.5;
    return <polygon data-mark="ARROW" points={`${x},${y} ${bx + px},${by + py} ${bx - px},${by - py}`} fill={color} />;
  }
  if (mark === "CIRCLE")
    return <circle data-mark="CIRCLE" cx={x + ux * 6} cy={y + uy * 6} r={5} fill="var(--white)" stroke={color} strokeWidth={2} />;
  return null; // TAIL: no glyph
}

const FULL = { x: 0, y: 0, w: W, h: H };

export function PagGraph({ variables, edges, algorithm, orientations, selectedNode, selectedEdge, onSelectNode, onSelectEdge }: {
  variables: string[]; edges: Edge[]; algorithm: string; orientations?: EdgeOrientation[];
  selectedNode: string | null; selectedEdge: number | null;
  onSelectNode: (v: string | null) => void; onSelectEdge: (i: number | null) => void;
}) {
  const [pos, setPos] = useState<Pos>(() => layout(variables));
  const [view, setView] = useState(FULL);
  const [full, setFull] = useState(false);
  const [hover, setHover] = useState<{ x: number; y: number; text: string } | null>(null);
  const svgRef = useRef<SVGSVGElement>(null);
  const [search, setSearch] = useState("");
  const drag = useRef<{ kind: "pan" | "node"; node?: string; sx: number; sy: number; moved: boolean; view: typeof FULL } | null>(null);
  const hit = (v: string) => !search.trim() || v.toLowerCase().includes(search.trim().toLowerCase());
  const exportSvg = () => {
    const root = getComputedStyle(document.documentElement);
    const raw = new XMLSerializer().serializeToString(svgRef.current!).replace(/var\((--[a-z0-9-]+)\)/g, (_, k) => root.getPropertyValue(k).trim() || "#000");
    const url = URL.createObjectURL(new Blob([raw.replace("<svg ", '<svg xmlns="http://www.w3.org/2000/svg" ')], { type: "image/svg+xml" }));
    const a = document.createElement("a");
    a.href = url; a.download = "causal-graph.svg"; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  const incident = (e: Edge) => !selectedNode || e.source === selectedNode || e.target === selectedNode;

  useEffect(() => { setPos(layout(variables)); setView(FULL); }, [variables.join("|")]);
  useEffect(() => {
    if (!full) return;
    const onKey = (ev: KeyboardEvent) => { if (ev.key === "Escape") setFull(false); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [full]);

  const zoom = (f: number, cx = view.x + view.w / 2, cy = view.y + view.h / 2) =>
    setView((v) => { const w = Math.min(W * 3, Math.max(W / 6, v.w * f)), h = w * (H / W); return { x: cx - ((cx - v.x) / v.w) * w, y: cy - ((cy - v.y) / v.h) * h, w, h }; });
  // wheel needs a non-passive listener to stop the page scrolling while zooming the canvas
  useEffect(() => {
    const el = svgRef.current; if (!el) return;
    const h = (ev: WheelEvent) => {
      ev.preventDefault();
      const r = el.getBoundingClientRect();
      zoom(ev.deltaY > 0 ? 1.12 : 1 / 1.12, view.x + ((ev.clientX - r.left) / r.width) * view.w, view.y + ((ev.clientY - r.top) / r.height) * view.h);
    };
    el.addEventListener("wheel", h, { passive: false });
    return () => el.removeEventListener("wheel", h);
  }, [view]);

  const toSvg = (ev: { clientX: number; clientY: number }) => {
    const r = svgRef.current!.getBoundingClientRect();
    return { x: view.x + ((ev.clientX - r.left) / r.width) * view.w, y: view.y + ((ev.clientY - r.top) / r.height) * view.h, k: view.w / r.width };
  };
  const onDown = (ev: React.PointerEvent, node?: string) => {
    (ev.currentTarget as Element).setPointerCapture?.(ev.pointerId);
    drag.current = { kind: node ? "node" : "pan", node, sx: ev.clientX, sy: ev.clientY, moved: false, view };
    if (node) ev.stopPropagation();
  };
  const onMove = (ev: React.PointerEvent) => {
    const d = drag.current; if (!d) return;
    const dx = ev.clientX - d.sx, dy = ev.clientY - d.sy;
    if (Math.hypot(dx, dy) > 3) d.moved = true;
    if (!d.moved) return;
    const k = toSvg(ev).k;
    if (d.kind === "pan") setView({ ...d.view, x: d.view.x - dx * k, y: d.view.y - dy * k });
    else { const p = toSvg(ev); setPos((q) => ({ ...q, [d.node!]: { x: p.x, y: p.y } })); }
  };
  const onUp = () => { setTimeout(() => { drag.current = null; }, 0); };
  const moved = () => !!drag.current?.moved;

  return (
    <div className={`graph-canvas${full ? " full" : ""}`} data-testid="graph-canvas">
      <div className="graph-tools" role="toolbar" aria-label="Graph view controls">
        <input aria-label="Search variables" placeholder="Search variables" value={search} onChange={(e) => setSearch(e.target.value)}
               onKeyDown={(e) => { if (e.key === "Enter") { const m = variables.find(hit); if (m) { onSelectEdge(null); onSelectNode(m); } } }}
               style={{ minHeight: 30, padding: "3px 8px", width: 150 }} />
        <button className="btn small" onClick={exportSvg}>Export SVG</button>
        <button className="btn small" aria-label="Zoom in" onClick={() => zoom(1 / 1.25)}>+</button>
        <button className="btn small" aria-label="Zoom out" onClick={() => zoom(1.25)}>−</button>
        <button className="btn small" onClick={() => setView(FULL)}>Fit</button>
        <button className="btn small" onClick={() => { setPos(layout(variables)); setView(FULL); }}>Reset layout</button>
        <button className="btn small" aria-pressed={full} onClick={() => setFull((f) => !f)}>{full ? "Exit full screen" : "Full screen"}</button>
      </div>
      <div className="graph-wrap" style={full ? { flex: 1, minHeight: 0 } : undefined}>
        <svg ref={svgRef} viewBox={`${view.x} ${view.y} ${view.w} ${view.h}`} role="img" aria-label={`Causal graph: ${variables.length} variables, ${edges.length} edges`}
             style={{ cursor: drag.current?.kind === "pan" ? "grabbing" : "grab", height: full ? "100%" : undefined }}
             onPointerDown={(ev) => onDown(ev)} onPointerMove={onMove} onPointerUp={onUp}
             onClick={() => { if (!moved()) { onSelectNode(null); onSelectEdge(null); } }}>
          {edges.map((e, i) => {
            const a = pos[e.source], b = pos[e.target];
            if (!a || !b) return null;
            const cls = edgeClass(e);
            const p = exitPoint(a.x, a.y, b.x, b.y, nodeW(e.source));
            const q = exitPoint(b.x, b.y, a.x, a.y, nodeW(e.target));
            const on = incident(e) && (selectedEdge === null || selectedEdge === i);
            const color = COLORS[cls], isSel = selectedEdge === i;
            const bk = orientationFor(e, orientations)?.orientation_source === "background_knowledge";
            return (
              <g key={i} data-testid="pag-edge" data-class={cls} data-notation={e.notation} data-bk={bk ? "true" : undefined} opacity={on ? 1 : 0.18}
                 style={{ cursor: "pointer" }}
                 onPointerDown={(ev) => ev.stopPropagation()}
                 onClick={(ev) => { ev.stopPropagation(); onSelectEdge(i); }}
                 onMouseMove={(ev) => {
                   const r = svgRef.current!.getBoundingClientRect();
                   setHover({ x: ev.clientX - r.left + 12, y: ev.clientY - r.top + 12, text: `${e.notation} · ${cls}` });
                 }}
                 onMouseLeave={() => setHover(null)}>
                <line x1={p.x} y1={p.y} x2={q.x} y2={q.y} stroke="transparent" strokeWidth={16} />
                {isSel && <line x1={p.x} y1={p.y} x2={q.x} y2={q.y} stroke="var(--sun)" strokeWidth={9} strokeLinecap="round" opacity={0.9} />}
                <line x1={p.x + p.ux * (e.source_endpoint === "TAIL" ? 0 : 10)} y1={p.y + p.uy * (e.source_endpoint === "TAIL" ? 0 : 10)}
                      x2={q.x + q.ux * (e.target_endpoint === "TAIL" ? 0 : 10)} y2={q.y + q.uy * (e.target_endpoint === "TAIL" ? 0 : 10)}
                      stroke={color} strokeWidth={isSel ? 3 : 2} strokeDasharray={DASH[cls]} strokeLinecap="round" />
                <Mark mark={e.source_endpoint} x={p.x} y={p.y} ux={p.ux} uy={p.uy} color={color} />
                <Mark mark={e.target_endpoint} x={q.x} y={q.y} ux={q.ux} uy={q.uy} color={color} />
                {bk && <text x={(p.x + q.x) / 2} y={(p.y + q.y) / 2 - 6} textAnchor="middle" fontSize={10} fontFamily="var(--mono)" fill="var(--ink)" fontWeight={700} style={{ userSelect: "none" }}>BK</text>}
              </g>
            );
          })}
          {variables.map((v) => {
            const { x, y } = pos[v];
            const w = nodeW(v);
            const sel = selectedNode === v;
            return (
              <g key={v} data-testid="pag-node" opacity={hit(v) ? 1 : 0.25} role="button" tabIndex={0} aria-pressed={sel} aria-label={`Variable ${v}`}
                 style={{ cursor: "pointer" }}
                 onPointerDown={(ev) => onDown(ev, v)}
                 onClick={(ev) => { ev.stopPropagation(); if (moved()) return; onSelectEdge(null); onSelectNode(sel ? null : v); }}
                 onKeyDown={(ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); onSelectNode(sel ? null : v); } }}>
                <rect x={x - w / 2} y={y - NH / 2} width={w} height={NH} rx={9} fill={sel ? "var(--sun)" : search.trim() && hit(v) ? "var(--sun-pale)" : "var(--cream)"}
                      stroke={sel ? "var(--ink)" : "var(--line)"} strokeWidth={sel ? 2.5 : 1.2} />
                <text x={x} y={y + 4.5} textAnchor="middle" fill="var(--ink)" fontSize={13} fontWeight={sel ? 700 : 500} fontFamily="var(--mono)" style={{ userSelect: "none" }}>{v}</text>
              </g>
            );
          })}
        </svg>
        <svg className="minimap" viewBox={`0 0 ${W} ${H}`} aria-label="Graph minimap" onPointerDown={(ev) => {
          const r = ev.currentTarget.getBoundingClientRect();
          setView((v) => ({ ...v, x: ((ev.clientX - r.left) / r.width) * W - v.w / 2, y: ((ev.clientY - r.top) / r.height) * H - v.h / 2 }));
        }}>
          <rect width={W} height={H} fill="#fff" />
          {edges.map((e, i) => pos[e.source] && pos[e.target] && <line key={i} x1={pos[e.source].x} y1={pos[e.source].y} x2={pos[e.target].x} y2={pos[e.target].y} stroke="#8f8b7c" strokeWidth={3} />)}
          {variables.map((v) => <circle key={v} cx={pos[v].x} cy={pos[v].y} r={12} fill={selectedNode === v ? "#f4c542" : "#55594f"} stroke="#20221e" strokeWidth={2} />)}
          <rect x={view.x} y={view.y} width={view.w} height={view.h} fill="#f4c542" fillOpacity={0.15} stroke="#20221e" strokeWidth={5} />
        </svg>
        {hover && <div className="tooltip" style={{ left: hover.x, top: hover.y }}>{hover.text}</div>}
      </div>
      <div className="legend" aria-label="Edge legend" style={{ padding: "8px 14px 10px", marginTop: 0, borderTop: "1px solid var(--border)" }}>
        <LegendItem cls="definite" label={algorithm === "pc" ? "directed (CPDAG)" : "definite  -->"} glyph="arrow" />
        <LegendItem cls="uncertain" label="partially directed  o->  ·  unresolved  o-o" glyph="circle" />
        <LegendItem cls="bidirected" label="latent common cause  <->" glyph="arrow" />
        <LegendItem cls="undirected" label="undirected  ---" glyph="none" />
        {orientations?.some((o) => o.orientation_source === "background_knowledge") &&
          <span><b className="mono">BK</b> <span className="mono">mark supplied by background knowledge, not learned</span></span>}
        <span className="muted">Scroll to zoom · drag to pan · drag a node to rearrange</span>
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
        {glyph === "circle" && <circle cx="33" cy="6" r="4.5" fill="var(--white)" stroke={c} strokeWidth="2" />}
      </svg>
      <span className="mono">{label}</span>
    </span>
  );
}
