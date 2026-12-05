import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { API_BASE, api } from "../api/client";
import type { ExecEvent, ExecStage, ExecStatus, ExecutionRecord } from "../api/types";

const LABEL: Record<string, string> = {
  dataset: "Dataset", quality: "Data quality", regime: "Operating regime", routing: "Routing", discovery: "Discovery",
  model: "Partial SCM", identification: "Identification", estimation: "Estimation", diagnostics: "Slope diagnostic",
  memory: "Memory", persistence: "Saved",
};
// Colour plus a glyph, so status never depends on colour alone.
const LOOK: Record<string, { glyph: string; color: string; text: string }> = {
  PENDING: { glyph: "○", color: "#8a97b0", text: "Pending" }, QUEUED: { glyph: "◔", color: "#8a97b0", text: "Queued" },
  RUNNING: { glyph: "◐", color: "#4da3ff", text: "Running" }, COMPLETED: { glyph: "✓", color: "#3ecf8e", text: "Completed" },
  ABSTAINED: { glyph: "⊘", color: "#f5a524", text: "Abstained" }, AWAITING_INPUT: { glyph: "?", color: "#a78bfa", text: "Needs your input" },
  FAILED: { glyph: "✕", color: "#f4617f", text: "Failed" }, SKIPPED: { glyph: "–", color: "#8a97b0", text: "Skipped" },
};
const look = (s: string) => LOOK[s] ?? LOOK.PENDING;
const cut = (s: string, n: number) => (s.length > n ? `${s.slice(0, n - 1)}…` : s);
const STOPS = new Set(['FAILED', 'ABSTAINED', 'AWAITING_INPUT']);
const ms = (v: number | null) => (v == null ? "—" : v < 1000 ? `${v.toFixed(v < 10 ? 1 : 0)} ms` : `${(v / 1000).toFixed(2)} s`);

/** Live record of a run: Server-Sent Events when the browser has them, polling otherwise. Every update is the server's. */
export function useExecution(runId: string | null) {
  const [rec, setRec] = useState<ExecutionRecord | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    setRec(null); setError(null);
    if (!runId) return;
    let stop = false, es: EventSource | null = null, timer: ReturnType<typeof setTimeout> | null = null;
    const pull = async () => {
      try {
        const r = await api.execution(runId);
        if (stop) return;
        setRec(r);
        return r.overall_status !== "RUNNING";
      } catch (e) { if (!stop) setError(e instanceof Error ? e.message : String(e)); return true; }
    };
    const poll = async () => { if (!(await pull()) && !stop) timer = setTimeout(poll, 700); };
    pull().then((done) => {
      if (done || stop) return;
      if (typeof EventSource === "undefined") { timer = setTimeout(poll, 700); return; }
      es = new EventSource(`${API_BASE}/executions/${runId}/stream`);
      es.addEventListener("execution", () => { void pull(); });
      es.addEventListener("end", () => { es?.close(); void pull(); });
      es.onerror = () => { es?.close(); es = null; if (!stop) timer = setTimeout(poll, 1000); };  // reconnect by polling
    });
    return () => { stop = true; es?.close(); if (timer) clearTimeout(timer); };
  }, [runId]);
  return { rec, error };
}

const NW = 190, NH = 62, GX = 230, GY = 86;  // levels run top to bottom; parallel stages sit side by side

function layout(rec: ExecutionRecord) {
  const depth: Record<string, number> = {};
  const deps = (n: string) => rec.graph.edges.filter(([, t]) => t === n).map(([f]) => f);
  for (const n of rec.graph.nodes) depth[n] = Math.max(-1, ...deps(n).map((d) => depth[d])) + 1;
  const cols: Record<number, string[]> = {};
  rec.graph.nodes.forEach((n) => (cols[depth[n]] ??= []).push(n));
  const rows = Math.max(...Object.values(cols).map((c) => c.length));
  const pos: Record<string, { x: number; y: number }> = {};
  Object.entries(cols).forEach(([d, names]) => names.forEach((n, i) => {
    pos[n] = { x: (i + (rows - names.length) / 2) * GX, y: Number(d) * GY };
  }));
  const w = (rows - 1) * GX + NW, h = Math.max(...Object.values(depth)) * GY + NH;
  return { pos, w, h };
}

type View = { k: number; x: number; y: number };

/** The execution DAG: positions come from the record's own dependency edges. Wheel zooms, drag pans, Fit re-centres. */
function Canvas({ rec, selected, onSelect }: { rec: ExecutionRecord; selected: string; onSelect: (n: string) => void }) {
  const { pos, w, h } = useMemo(() => layout(rec), [rec.graph]);
  const box = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 900, h: 460 });
  const [view, setView] = useState<View>({ k: 1, x: 0, y: 0 });
  const drag = useRef<{ x: number; y: number; vx: number; vy: number; moved: boolean } | null>(null);
  const by = Object.fromEntries(rec.stages.map((s) => [s.stage_name, s]));
  const fit = (sz = size): View => {
    const k = Math.min(1.3, (sz.w - 60) / w, (sz.h - 40) / h);
    return { k, x: (sz.w - w * k) / 2, y: (sz.h - h * k) / 2 };
  };
  useLayoutEffect(() => {
    const el = box.current; if (!el) return;
    const sz = { w: el.clientWidth || 900, h: el.clientHeight || 460 };
    setSize(sz); setView(fit(sz));
  }, [w, h]);
  const zoom = (f: number, cx = size.w / 2, cy = size.h / 2) => setView((v) => {
    const k = Math.min(3, Math.max(0.25, v.k * f));
    return { k, x: cx - ((cx - v.x) / v.k) * k, y: cy - ((cy - v.y) / v.k) * k };
  });
  useEffect(() => {  // non-passive so the page does not scroll while zooming
    const el = box.current; if (!el) return;
    const on = (e: WheelEvent) => { e.preventDefault(); const r = el.getBoundingClientRect(); zoom(e.deltaY < 0 ? 1.12 : 1 / 1.12, e.clientX - r.left, e.clientY - r.top); };
    el.addEventListener("wheel", on, { passive: false });
    return () => el.removeEventListener("wheel", on);
  }, [size]);
  const related = new Set(rec.graph.edges.filter(([f, t]) => f === selected || t === selected).map(([f, t]) => `${f}>${t}`));
  const stop = rec.stages.find((x) => STOPS.has(x.status))?.stage_name;  // the first stage that ended the run
  const ms_ = Math.min(130 / w, 120 / h), mm = { w: w * ms_, h: h * ms_ };  // fits a 130x120 inset whatever the graph's shape
  return (
    <div className="sx-canvas" ref={box} data-testid="exec-dag"
      onPointerDown={(e) => { drag.current = { x: e.clientX, y: e.clientY, vx: view.x, vy: view.y, moved: false }; }}
      onPointerMove={(e) => { const d = drag.current; if (!d) return; const dx = e.clientX - d.x, dy = e.clientY - d.y;
        if (Math.abs(dx) + Math.abs(dy) > 3) d.moved = true; if (d.moved) setView((v) => ({ ...v, x: d.vx + dx, y: d.vy + dy })); }}
      onPointerUp={() => { drag.current = null; }} onPointerLeave={() => { drag.current = null; }}>
      <svg width="100%" height="100%" role="group" aria-label="Investigation stages and their dependencies">
        <defs><marker id="sx-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0L8 4L0 8z" fill="#5b6b8a" /></marker>
          <marker id="sx-arrow-on" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0L8 4L0 8z" fill="#9db4e0" /></marker></defs>
        <g transform={`translate(${view.x},${view.y}) scale(${view.k})`}>
          {rec.graph.edges.map(([f, t]) => {
            const a = pos[f], b = pos[t], on = related.has(`${f}>${t}`), x1 = a.x + NW / 2, y1 = a.y + NH, x2 = b.x + NW / 2, y2 = b.y;
            return <path key={`${f}-${t}`} data-edge={`${f}>${t}`} d={`M${x1} ${y1} C${x1} ${y1 + 22} ${x2} ${y2 - 22} ${x2} ${y2 - 2}`} fill="none"
              stroke={on ? "#9db4e0" : "#33415f"} strokeWidth={on ? 1.6 : 1} strokeDasharray={by[t]?.status === "SKIPPED" ? "4 3" : undefined}
              markerEnd={on ? "url(#sx-arrow-on)" : "url(#sx-arrow)"} />;
          })}
          {rec.graph.nodes.map((n) => {
            const st = by[n], l = look(st.status), p = pos[n], sel = n === selected, here = n === stop;
            const tip = [`${LABEL[n] ?? n}: ${l.text}`, st.summary, st.skip_reason && `Skipped: ${st.skip_reason}`, st.error && `Error: ${st.error}`,
              st.warnings.length ? `${st.warnings.length} warning(s)` : null, st.dependencies.length ? `After: ${st.dependencies.map((d) => LABEL[d] ?? d).join(", ")}` : null]
              .filter(Boolean).join(" · ");
            return (
              <g key={n} transform={`translate(${p.x},${p.y})`} tabIndex={0} role="button" data-testid={`exec-node-${n}`} data-status={st.status}
                aria-label={`${LABEL[n] ?? n}: ${l.text}${st.duration_ms != null ? `, ${ms(st.duration_ms)}` : ""}`} aria-pressed={sel}
                onClick={() => { if (!drag.current?.moved) onSelect(n); }} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onSelect(n); } }}
                style={{ cursor: "pointer" }}>
                <title>{tip}</title>
                {here && <text x={0} y={-6} fontSize={11} fontWeight={700} fill={l.color}>■ {n === "routing" && st.status === "AWAITING_INPUT" ? "approval gate: waiting for you" : "stopped here"}</text>}
                <rect width={NW} height={NH} rx={6} fill={sel ? "#1d2a47" : "#141d33"} stroke={l.color} strokeWidth={sel || here ? 2.6 : 1.2} strokeDasharray={st.status === "SKIPPED" ? "4 3" : undefined} />
                <rect width={4} height={NH} rx={2} fill={l.color} />
                <text x={14} y={18} fontSize={12.5} fontWeight={600} fill="#e6ecf8">{LABEL[n] ?? n}</text>
                <text x={14} y={34} fontSize={11.5} fill={l.color}>{l.glyph} {l.text}{st.duration_ms != null ? ` · ${ms(st.duration_ms)}` : ""}{st.warnings.length ? ` · ⚠ ${st.warnings.length}` : ""}</text>
                <text x={14} y={52} fontSize={11} fill="#9fb0cf">{cut(st.skip_reason ? `skipped: ${st.skip_reason}` : st.summary ?? "", 30)}</text>
              </g>
            );
          })}
        </g>
      </svg>
      <div className="sx-tools" onPointerDown={(e) => e.stopPropagation()}>
        <button aria-label="Zoom in" onClick={() => zoom(1.25)}>+</button><button aria-label="Zoom out" onClick={() => zoom(0.8)}>−</button>
        <button aria-label="Fit graph to view" onClick={() => setView(fit())}>Fit</button>
      </div>
      <svg className="sx-mini" width={mm.w} height={mm.h} aria-hidden onPointerDown={(e) => e.stopPropagation()}>
        {rec.graph.nodes.map((n) => <rect key={n} x={pos[n].x * ms_} y={pos[n].y * ms_} width={NW * ms_} height={NH * ms_} fill={look(by[n].status).color} opacity={0.8} />)}
        <rect x={(-view.x / view.k) * ms_} y={(-view.y / view.k) * ms_} width={(size.w / view.k) * ms_} height={(size.h / view.k) * ms_} fill="none" stroke="#9db4e0" strokeWidth={1} />
      </svg>
    </div>
  );
}

const pretty = (v: unknown) => JSON.stringify(v, null, 2);
const D = ({ t, n, open, children }: { t: string; n?: number; open?: boolean; children: React.ReactNode }) => (
  <details className="sx-d" open={open}><summary>{t}{n !== undefined ? ` · ${n}` : ""}</summary>{children}</details>);

function Inspector({ stage, events, rec }: { stage: ExecStage; events: ExecEvent[]; rec: ExecutionRecord }) {
  const l = look(stage.status);
  return (
    <aside className="sx-inspector" data-testid="stage-inspector" aria-label="Stage details">
      <h3>{LABEL[stage.stage_name]} <span style={{ color: l.color }}>{l.glyph} {l.text}</span></h3>
      {stage.summary && <p>{stage.summary}</p>}
      {stage.skip_reason && <p className="sx-note">Skipped because: {stage.skip_reason}</p>}
      {stage.error && <p role="alert" className="sx-err">Error: {stage.error}</p>}
      <dl>
        <dt>Started</dt><dd>{stage.started_at?.slice(11, 23) ?? "—"}</dd>
        <dt>Finished</dt><dd>{stage.finished_at?.slice(11, 23) ?? "—"}</dd>
        <dt>Duration</dt><dd>{ms(stage.duration_ms)}</dd>
        <dt>Depends on</dt><dd>{stage.dependencies.length ? stage.dependencies.map((d) => LABEL[d]).join(", ") : "nothing"}</dd>
      </dl>
      {stage.warnings.length > 0 && <D t="Warnings" n={stage.warnings.length} open><ul>{stage.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul></D>}
      {stage.assumptions.length > 0 && <D t="Assumptions" n={stage.assumptions.length}><ul>{stage.assumptions.map((w, i) => <li key={i}>{w}</li>)}</ul></D>}
      {stage.evidence.length > 0 && <D t="Evidence" n={stage.evidence.length}><pre>{pretty(stage.evidence)}</pre></D>}
      {stage.configuration != null && <D t="Configuration"><pre>{pretty(stage.configuration)}</pre></D>}
      {stage.input_reference != null && <D t="Inputs"><pre>{pretty(stage.input_reference)}</pre></D>}
      {stage.output_reference != null && <D t="Outputs"><pre>{pretty(stage.output_reference)}</pre></D>}
      <D t="Events" n={events.length} open={events.length > 0 && events.length < 6}>
        <ul>{events.map((e) => <li key={e.sequence}><span className="sx-mono">#{e.sequence} {e.timestamp.slice(11, 23)}</span> {e.type}</li>)}</ul></D>
      <p className="sx-note">Configuration fingerprint <span className="sx-mono">{rec.configuration_fingerprint?.slice(0, 16) ?? "not yet computed"}</span></p>
    </aside>
  );
}

export function ExecutionStudio({ rec, title = "Execution" }: { rec: ExecutionRecord; title?: string }) {
  const [sel, setSel] = useState("");
  const running = rec.stages.find((s) => s.status === "RUNNING")?.stage_name;
  const selected = sel || running || rec.stages.find((s) => s.status === "FAILED" || s.status === "ABSTAINED" || s.status === "AWAITING_INPUT")?.stage_name || "dataset";
  const stage = rec.stages.find((s) => s.stage_name === selected) ?? rec.stages[0];
  const o = look(rec.overall_status === "RUNNING" ? "RUNNING" : rec.overall_status);
  return (
    <section className="studio" data-testid="execution-studio" aria-label={title}>
      <header className="sx-head">
        <strong>{title}</strong>
        <span className="sx-badge" role="status" data-testid="exec-overall" style={{ color: o.color, borderColor: o.color }}>{o.glyph} {rec.interrupted ? "Interrupted" : o.text}</span>
        <span className="sx-mono">{rec.treatment} → {rec.outcome}</span>
        <span className="sx-mono">{rec.run_id}</span>
        <span>{rec.overall_status === "RUNNING" ? "running" : ms(rec.duration_ms)}</span>
        {rec.warnings.length > 0 && <span style={{ color: "#f5a524" }}>⚠ {rec.warnings.length} warning{rec.warnings.length > 1 ? "s" : ""}</span>}
        {rec.headline && <span className="sx-headline">{rec.headline}</span>}
      </header>
      <p className="sx-note" style={{ margin: 0, padding: "6px 14px" }}><b>Execution DAG</b>: the workflow's stages and what each depends on. It is not the routing
        decision (see the routing graph) and not the causal graph (see the PAG). Hover a stage for a summary; select it for details.</p>
      <div className="sx-body">
        <Canvas rec={rec} selected={selected} onSelect={setSel} />
        <Inspector stage={stage} rec={rec} events={rec.events.filter((e) => e.stage_id === stage.stage_id)} />
      </div>
      <details className="sx-d sx-all">
        <summary>All events (ordered) · {rec.events.length}</summary>
        <ol data-testid="exec-events">{rec.events.map((e) => (
          <li key={e.sequence}><span className="sx-mono">#{e.sequence} {e.timestamp.slice(11, 23)}</span> {e.type}{e.stage_id ? ` · ${e.stage_id.split(":")[1]}` : ""}</li>))}</ol>
      </details>
    </section>
  );
}

export type { ExecStatus };
