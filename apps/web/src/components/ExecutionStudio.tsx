import { useEffect, useMemo, useState } from "react";
import { api } from "../api/client";
import type { ExecEvent, ExecStage, ExecStatus, ExecutionRecord } from "../api/types";
import { Disclosure } from "./ui";

const LABEL: Record<string, string> = {
  dataset: "Dataset", quality: "Data quality", regime: "Operating regime", routing: "Routing", discovery: "Discovery",
  model: "Partial SCM", identification: "Identification", estimation: "Estimation", diagnostics: "Slope diagnostic",
  memory: "Memory", persistence: "Saved",
};
// Colour plus a glyph, so status never depends on colour alone.
const LOOK: Record<string, { glyph: string; color: string; text: string }> = {
  PENDING: { glyph: "○", color: "#6b6d64", text: "Pending" }, QUEUED: { glyph: "◔", color: "#6b6d64", text: "Queued" },
  RUNNING: { glyph: "◐", color: "#2f6a92", text: "Running" }, COMPLETED: { glyph: "✓", color: "#1c7049", text: "Completed" },
  ABSTAINED: { glyph: "⊘", color: "#8f5510", text: "Abstained" }, AWAITING_INPUT: { glyph: "?", color: "#7b4fb3", text: "Needs your input" },
  FAILED: { glyph: "✕", color: "#b03e34", text: "Failed" }, SKIPPED: { glyph: "–", color: "#6b6d64", text: "Skipped" },
};
const look = (s: string) => LOOK[s] ?? LOOK.PENDING;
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
      es = new EventSource(`/api/executions/${runId}/stream`);
      es.addEventListener("execution", () => { void pull(); });
      es.addEventListener("end", () => { es?.close(); void pull(); });
      es.onerror = () => { es?.close(); es = null; if (!stop) timer = setTimeout(poll, 1000); };  // reconnect by polling
    });
    return () => { stop = true; es?.close(); if (timer) clearTimeout(timer); };
  }, [runId]);
  return { rec, error };
}

function layout(rec: ExecutionRecord) {
  const depth: Record<string, number> = {};
  const deps = (n: string) => rec.graph.edges.filter(([, t]) => t === n).map(([f]) => f);
  for (const n of rec.graph.nodes) depth[n] = Math.max(-1, ...deps(n).map((d) => depth[d])) + 1;
  const cols: Record<number, string[]> = {};
  rec.graph.nodes.forEach((n) => (cols[depth[n]] ??= []).push(n));
  const pos: Record<string, { x: number; y: number }> = {};
  const rows = Math.max(...Object.values(cols).map((c) => c.length));
  Object.entries(cols).forEach(([d, names]) => names.forEach((n, i) => {
    pos[n] = { x: 70 + Number(d) * 118, y: 38 + (i + (rows - names.length) / 2) * 62 };
  }));
  return { pos, width: 140 + Math.max(...Object.values(depth)) * 118, height: 76 + (rows - 1) * 62 };
}

function Dag({ rec, selected, onSelect }: { rec: ExecutionRecord; selected: string; onSelect: (n: string) => void }) {
  const { pos, width, height } = useMemo(() => layout(rec), [rec.graph]);
  const by = Object.fromEntries(rec.stages.map((s) => [s.stage_name, s]));
  return (
    <svg viewBox={`0 0 ${width} ${height}`} role="group" aria-label="Investigation stages and their dependencies" data-testid="exec-dag"
      style={{ width: "100%", maxHeight: 300 }}>
      <defs><marker id="exec-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">
        <path d="M0 0L8 4L0 8z" fill="#8f8b7c" /></marker></defs>
      {rec.graph.edges.map(([f, t]) => {
        const a = pos[f], b = pos[t];
        const active = by[f]?.status === "COMPLETED" && by[t]?.status !== "PENDING";
        return <path key={`${f}-${t}`} d={`M${a.x + 44} ${a.y} C${a.x + 74} ${a.y} ${b.x - 74} ${b.y} ${b.x - 46} ${b.y}`} fill="none"
          stroke={active ? "#55594f" : "#c9c5b6"} strokeWidth={1.5} strokeDasharray={by[t]?.status === "SKIPPED" ? "3 3" : undefined} markerEnd="url(#exec-arrow)" />;
      })}
      {rec.graph.nodes.map((n) => {
        const st = by[n], l = look(st.status), p = pos[n], sel = n === selected;
        return (
          <g key={n} transform={`translate(${p.x - 44},${p.y - 20})`} tabIndex={0} role="button" data-testid={`exec-node-${n}`} data-status={st.status}
            aria-label={`${LABEL[n] ?? n}: ${l.text}${st.duration_ms != null ? `, ${ms(st.duration_ms)}` : ""}`} aria-pressed={sel}
            onClick={() => onSelect(n)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onSelect(n); } }} style={{ cursor: "pointer", outline: "none" }}>
            <rect width={88} height={40} rx={8} fill={st.status === "RUNNING" ? "#e5eff6" : "#fff"} stroke={l.color} strokeWidth={sel ? 3 : 1.5} strokeDasharray={st.status === "SKIPPED" ? "4 3" : undefined} />
            <text x={8} y={16} fontSize={11} fontWeight={650} fill="#20221e">{LABEL[n] ?? n}</text>
            <text x={8} y={32} fontSize={10.5} fill={l.color}>{l.glyph} {st.duration_ms != null ? ms(st.duration_ms) : l.text}</text>
          </g>
        );
      })}
    </svg>
  );
}

function Timeline({ rec, selected, onSelect }: { rec: ExecutionRecord; selected: string; onSelect: (n: string) => void }) {
  const t0 = Date.parse(rec.started_at);
  const timed = rec.stages.filter((s) => s.started_at && s.finished_at);
  const end = Math.max(1, ...timed.map((s) => Date.parse(s.finished_at!) - t0));
  return (
    <ol className="plain" data-testid="exec-timeline" aria-label="Stage timeline (measured start and end times)">
      {rec.stages.map((s) => {
        const l = look(s.status);
        const a = s.started_at ? Date.parse(s.started_at) - t0 : 0;
        const b = s.finished_at ? Date.parse(s.finished_at) - t0 : s.started_at ? Math.max(end, Date.now() - t0) : 0;
        return (
          <li key={s.stage_name} className="row" style={{ gap: 10, alignItems: "center", marginBottom: 4 }}>
            <button className="btn" style={{ width: 138, justifyContent: "flex-start", fontWeight: s.stage_name === selected ? 700 : 500 }} onClick={() => onSelect(s.stage_name)}>
              <span aria-hidden style={{ color: l.color }}>{l.glyph}</span> {LABEL[s.stage_name]}
            </button>
            <div style={{ position: "relative", flex: 1, height: 14, background: "#efece1", borderRadius: 4 }}>
              {s.started_at && <div title={`${ms(s.duration_ms)}`} style={{ position: "absolute", left: `${(a / end) * 100}%`, width: `${Math.max(((b - a) / end) * 100, 0.8)}%`, top: 0, bottom: 0, background: l.color, borderRadius: 4, opacity: 0.85 }} />}
            </div>
            <span className="mono muted" style={{ width: 70, textAlign: "right" }}>{ms(s.duration_ms)}</span>
          </li>
        );
      })}
    </ol>
  );
}

const pretty = (v: unknown) => JSON.stringify(v, null, 2);

function Inspector({ stage, events, rec }: { stage: ExecStage; events: ExecEvent[]; rec: ExecutionRecord }) {
  const l = look(stage.status);
  return (
    <div data-testid="stage-inspector" className="stack">
      <h3 style={{ margin: 0 }}>{LABEL[stage.stage_name]} <span style={{ color: l.color }}>{l.glyph} {l.text}</span></h3>
      {stage.summary && <p>{stage.summary}</p>}
      {stage.skip_reason && <p className="muted">Skipped because: {stage.skip_reason}</p>}
      {stage.error && <p role="alert" style={{ color: "var(--critical)" }}>Error: {stage.error}</p>}
      <dl className="kv">
        <dt>Started</dt><dd className="mono">{stage.started_at?.slice(11, 23) ?? "—"}</dd>
        <dt>Finished</dt><dd className="mono">{stage.finished_at?.slice(11, 23) ?? "—"}</dd>
        <dt>Duration</dt><dd>{ms(stage.duration_ms)}</dd>
        <dt>Depends on</dt><dd>{stage.dependencies.length ? stage.dependencies.map((d) => LABEL[d]).join(", ") : "nothing"}</dd>
      </dl>
      {stage.warnings.length > 0 && <Disclosure title="Warnings" count={stage.warnings.length} open><ul>{stage.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul></Disclosure>}
      {stage.assumptions.length > 0 && <Disclosure title="Assumptions" count={stage.assumptions.length}><ul>{stage.assumptions.map((w, i) => <li key={i}>{w}</li>)}</ul></Disclosure>}
      {stage.configuration != null && <Disclosure title="Configuration"><pre className="mono">{pretty(stage.configuration)}</pre></Disclosure>}
      {stage.input_reference != null && <Disclosure title="Inputs"><pre className="mono">{pretty(stage.input_reference)}</pre></Disclosure>}
      {stage.output_reference != null && <Disclosure title="Outputs (references)"><pre className="mono" style={{ maxHeight: 220, overflow: "auto" }}>{pretty(stage.output_reference)}</pre></Disclosure>}
      <Disclosure title="Events for this stage" count={events.length}>
        <ul>{events.map((e) => <li key={e.sequence}><span className="mono">#{e.sequence} {e.timestamp.slice(11, 23)}</span> {e.type}</li>)}</ul>
      </Disclosure>
      <p className="muted">Configuration fingerprint <span className="mono">{rec.configuration_fingerprint?.slice(0, 16) ?? "not yet computed"}</span></p>
    </div>
  );
}

export function ExecutionStudio({ rec, title = "Execution" }: { rec: ExecutionRecord; title?: string }) {
  const [sel, setSel] = useState("");
  const running = rec.stages.find((s) => s.status === "RUNNING")?.stage_name;
  const selected = sel || running || rec.stages.find((s) => s.status === "FAILED" || s.status === "ABSTAINED" || s.status === "AWAITING_INPUT")?.stage_name || "dataset";
  const stage = rec.stages.find((s) => s.stage_name === selected) ?? rec.stages[0];
  const o = look(rec.overall_status === "RUNNING" ? "RUNNING" : rec.overall_status);
  return (
    <section className="panel" data-testid="execution-studio" aria-label={title}>
      <header className="panel-head">
        <h2>{title}</h2>
        <span className="badge neutral" role="status" data-testid="exec-overall" style={{ color: o.color }}>{o.glyph} {rec.interrupted ? "Interrupted" : o.text}</span>
      </header>
      <div className="panel-body stack">
        <p className="muted">
          Run <span className="mono">{rec.run_id}</span> · {rec.overall_status === "RUNNING" ? "running" : `finished in ${ms(rec.duration_ms)}`}
          {rec.headline ? ` · ${rec.headline}` : ""}
        </p>
        <Dag rec={rec} selected={selected} onSelect={setSel} />
        <div className="main-side">
          <Timeline rec={rec} selected={selected} onSelect={setSel} />
          <Inspector stage={stage} rec={rec} events={rec.events.filter((e) => e.stage_id === stage.stage_id)} />
        </div>
        <Disclosure title="All events (ordered)" count={rec.events.length}>
          <ol className="plain" data-testid="exec-events">{rec.events.map((e) => (
            <li key={e.sequence}><span className="mono">#{e.sequence} {e.timestamp.slice(11, 23)}</span> {e.type}{e.stage_id ? ` · ${e.stage_id.split(":")[1]}` : ""}</li>))}
          </ol>
        </Disclosure>
      </div>
    </section>
  );
}

export type { ExecStatus };
