import { useEffect, useRef, useState } from "react";
import { fmt } from "./ui";

/** Sampled row values: index i is dataset row i*stride. Missing values stay gaps, never interpolated. */
type Series = (number | null)[];

function extent(v: Series): [number, number] | null {
  let lo = Infinity, hi = -Infinity;
  for (const x of v) if (x !== null) { if (x < lo) lo = x; if (x > hi) hi = x; }
  return lo === Infinity ? null : [lo, hi === lo ? lo + 1 : hi];
}

export function Sparkline({ values, color = "var(--chart-1)" }: { values: Series; color?: string }) {
  const e = extent(values);
  if (!e || values.length < 2) return <span className="muted">no numeric data</span>;
  const [lo, hi] = e;
  const segs: string[][] = [[]];
  values.forEach((v, i) => (v === null ? segs.push([]) : segs[segs.length - 1].push(`${(i / (values.length - 1)) * 100},${26 - ((v - lo) / (hi - lo)) * 24}`)));
  return (
    <svg viewBox="0 0 100 28" preserveAspectRatio="none" aria-hidden>
      {segs.filter((s) => s.length > 1).map((s, i) => <polyline key={i} points={s.join(" ")} fill="none" stroke={color} strokeWidth={1.5} vectorEffect="non-scaling-stroke" />)}
    </svg>
  );
}

function download(name: string, blob: Blob) {
  const u = URL.createObjectURL(blob), a = document.createElement("a");
  a.href = u; a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(u), 1000);
}

/** One variable, one y-axis, on real sampled rows. Wheel = zoom, drag = select a row range, shift+drag = pan.
 *  Optional shaded windows, failure markers (rows flagged 1) and missing-value ticks. Colours are literals so PNG export is faithful. */
export function TimeSeries({ name, values, stride, windows, events, height = 260, onSelectRange }: {
  name: string; values: Series; stride: number; height?: number; events?: Series;
  windows?: { label: string; start: number; end: number; color: string }[];
  onSelectRange?: (startRow: number, endRow: number) => void;
}) {
  const svgRef = useRef<SVGSVGElement>(null);
  const [hover, setHover] = useState<number | null>(null);
  const n = values.length;
  const [view, setView] = useState<[number, number]>([0, Math.max(1, n - 1)]);
  const [brush, setBrush] = useState<[number, number] | null>(null);
  const drag = useRef<{ mode: "brush" | "pan"; a: number; view: [number, number] } | null>(null);
  useEffect(() => { setView([0, Math.max(1, n - 1)]); setBrush(null); }, [n, name]);
  const W = 900, H = height, L = 56, R = 12, T = 12, B = 34;
  const [v0, v1] = view;
  const e = extent(values.slice(Math.floor(v0), Math.ceil(v1) + 1));
  const [lo, hi] = e ?? [0, 1];
  const pad = (hi - lo) * 0.06, a = lo - pad, b = hi + pad;
  const x = (i: number) => L + ((i - v0) / (v1 - v0)) * (W - L - R);
  const y = (v: number) => T + (1 - (v - a) / (b - a)) * (H - T - B);
  const xr = (row: number) => x(row / stride);
  const idxAt = (cx: number) => { const r = svgRef.current!.getBoundingClientRect(); return v0 + (((cx - r.left) / r.width) * W - L) / (W - L - R) * (v1 - v0); };
  const clampI = (i: number) => Math.max(0, Math.min(n - 1, i));
  const lines: string[][] = [[]], missing: number[] = [];
  for (let i = Math.max(0, Math.floor(v0) - 1); i <= Math.min(n - 1, Math.ceil(v1) + 1); i++) {
    const v = values[i];
    if (v === null) { lines.push([]); missing.push(i); } else lines[lines.length - 1].push(`${x(i).toFixed(1)},${y(v).toFixed(1)}`);
  }
  const flagged: number[] = [];
  if (events) for (let i = 0; i < n; i++) if (events[i] === 1 && i >= v0 && i <= v1) flagged.push(i);
  const yt = Array.from({ length: 5 }, (_, i) => a + ((b - a) * i) / 4);
  const xt = Array.from({ length: 5 }, (_, i) => v0 + ((v1 - v0) * i) / 4);
  const hv = hover !== null ? values[hover] : null;
  const zoomed = v0 > 0 || v1 < n - 1;
  const zoomBy = (f: number, c = (v0 + v1) / 2) => {
    const w = Math.max(10, Math.min(n - 1, (v1 - v0) * f));
    let s0 = c - ((c - v0) / (v1 - v0)) * w; s0 = Math.max(0, Math.min(n - 1 - w, s0));
    setView([s0, s0 + w]);
  };
  const exportCsv = () => {
    const rows = ["row," + name];
    for (let i = Math.ceil(v0); i <= Math.floor(v1); i++) rows.push(`${i * stride},${values[i] ?? ""}`);
    download(`${name}.csv`, new Blob([rows.join("\n")], { type: "text/csv" }));
  };
  const exportPng = () => {
    const svg = svgRef.current!.cloneNode(true) as SVGSVGElement;
    svg.setAttribute("xmlns", "http://www.w3.org/2000/svg"); svg.setAttribute("width", String(W * 2)); svg.setAttribute("height", String(H * 2));
    const img = new Image();
    img.onload = () => {
      const c = document.createElement("canvas"); c.width = W * 2; c.height = H * 2;
      const g = c.getContext("2d")!; g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height); g.drawImage(img, 0, 0);
      c.toBlob((bl) => bl && download(`${name}.png`, bl));
    };
    img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(new XMLSerializer().serializeToString(svg));
  };
  useEffect(() => { // non-passive so the page does not scroll while zooming the chart
    const el = svgRef.current; if (!el) return;
    const h = (ev: WheelEvent) => { ev.preventDefault(); zoomBy(ev.deltaY > 0 ? 1.15 : 1 / 1.15, idxAt(ev.clientX)); };
    el.addEventListener("wheel", h, { passive: false });
    return () => el.removeEventListener("wheel", h);
  }, [n, view]);
  if (!e || n < 2) return <div className="empty">No numeric samples for {name}.</div>;
  const txt = { fill: "#55594f", fontSize: 11.5, fontFamily: "Inter, Segoe UI, sans-serif" };
  return (
    <div className="chart" data-testid="timeseries">
      <div className="row" style={{ justifyContent: "flex-end", marginBottom: 4, gap: 6 }}>
        <button className="btn small" aria-label={`Zoom in ${name}`} onClick={() => zoomBy(0.6)}>+</button>
        <button className="btn small" aria-label={`Zoom out ${name}`} onClick={() => zoomBy(1.6)}>−</button>
        <button className="btn small" disabled={!zoomed} onClick={() => setView([0, n - 1])}>Reset zoom</button>
        <button className="btn small" onClick={exportCsv}>CSV</button>
        <button className="btn small" onClick={exportPng}>PNG</button>
      </div>
      <svg ref={svgRef} viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${name} over rows, every ${stride}th row shown`} style={{ cursor: "crosshair", userSelect: "none" }}
           onPointerDown={(ev) => { (ev.currentTarget as Element).setPointerCapture?.(ev.pointerId); const i = clampI(idxAt(ev.clientX)); drag.current = { mode: ev.shiftKey ? "pan" : "brush", a: i, view }; if (!ev.shiftKey) setBrush([i, i]); }}
           onPointerMove={(ev) => {
             const i = clampI(idxAt(ev.clientX)); setHover(Math.round(i));
             const d = drag.current; if (!d) return;
             if (d.mode === "brush") setBrush([d.a, i]);
             else { const w = d.view[1] - d.view[0]; const s0 = Math.max(0, Math.min(n - 1 - w, d.view[0] - (i - d.a))); setView([s0, s0 + w]); }
           }}
           onPointerUp={() => { const d = drag.current; drag.current = null; if (d?.mode === "brush" && brush && Math.abs(brush[1] - brush[0]) < 2) setBrush(null); }}
           onMouseLeave={() => setHover(null)}>
        <rect x={0} y={0} width={W} height={H} fill="#fff" />
        {windows?.map((w) => <rect key={w.label} x={Math.max(L, xr(w.start))} y={T} width={Math.max(0, Math.min(W - R, xr(w.end)) - Math.max(L, xr(w.start)))} height={H - T - B} fill={w.color} opacity={0.12} />)}
        {yt.map((t, i) => <g key={i}><line x1={L} x2={W - R} y1={y(t)} y2={y(t)} stroke="#e8e4d8" /><text {...txt} x={L - 8} y={y(t) + 4} textAnchor="end">{fmt(t, Math.abs(b - a) < 10 ? 2 : 1)}</text></g>)}
        {xt.map((t, i) => <text key={i} {...txt} x={x(t)} y={H - 10} textAnchor="middle">{Math.round(t * stride).toLocaleString()}</text>)}
        <line x1={L} x2={W - R} y1={H - B} y2={H - B} stroke="#8f8b7c" />
        {lines.filter((l) => l.length > 1).map((l, i) => <polyline key={i} points={l.join(" ")} fill="none" stroke="#1f6fb5" strokeWidth={1.6} strokeLinejoin="round" />)}
        {flagged.map((i) => <line key={`f${i}`} x1={x(i)} x2={x(i)} y1={H - B - 10} y2={H - B} stroke="#b03e34" strokeWidth={2} />)}
        {missing.map((i) => <path key={`m${i}`} d={`M${x(i) - 4},${T} l4,7 l4,-7z`} fill="#8f5510"><title>missing value at row {i * stride}</title></path>)}
        {brush && <rect x={x(Math.min(...brush))} y={T} width={Math.abs(x(brush[1]) - x(brush[0]))} height={H - T - B} fill="#f4c542" opacity={0.35} stroke="#20221e" />}
        {hover !== null && hv !== null && drag.current === null && <g><line x1={x(hover)} x2={x(hover)} y1={T} y2={H - B} stroke="#55594f" strokeDasharray="3 3" /><circle cx={x(hover)} cy={y(hv)} r={5} fill="#1f6fb5" stroke="#fff" strokeWidth={2} /></g>}
      </svg>
      {hover !== null && hv !== null && <div className="chart-tip" style={{ left: `${(x(hover) / W) * 100}%`, top: (y(hv) / H) * 100 + "%" }}>row {(hover * stride).toLocaleString()} · {name} {fmt(hv, 3)}</div>}
      {brush && Math.abs(brush[1] - brush[0]) >= 2 && (() => {
        const s0 = Math.round(Math.min(...brush) * stride), s1 = Math.round(Math.max(...brush) * stride) + stride;
        return (
          <div className="row" style={{ marginTop: 6 }} data-testid="brush-bar">
            <b>Selected rows {s0.toLocaleString()} to {s1.toLocaleString()}</b>
            <button className="btn small" onClick={() => { setView([Math.min(...brush), Math.max(...brush)]); setBrush(null); }}>Zoom to selection</button>
            {onSelectRange && <button className="btn small" onClick={() => onSelectRange(s0, s1)}>Use as window</button>}
            <button className="btn small" onClick={() => setBrush(null)}>Clear</button>
          </div>
        );
      })()}
      <div className="muted" style={{ fontSize: 12.5 }}>
        x: dataset row · every {stride === 1 ? "row" : `${stride}th row`} shown · scroll to zoom, drag to select rows, shift+drag to pan
        {flagged.length > 0 && <> · <span style={{ borderBottom: "3px solid #b03e34" }}>red ticks</span> flagged failures</>}
        {missing.length > 0 && <> · <span style={{ color: "#8f5510" }}>▼</span> missing values</>}
        {windows?.map((w) => <span key={w.label}> · <span style={{ borderBottom: `3px solid ${w.color}` }}>{w.label}</span></span>)}
      </div>
    </div>
  );
}

/** Reference vs current distribution of one variable from the sampled series (shared bins, shared density axis). */
export function DistributionCompare({ name, values, stride, ref: refWin, cur }: {
  name: string; values: Series; stride: number; ref: { start: number; end: number }; cur: { start: number; end: number };
}) {
  const take = (w: { start: number; end: number }) => values.filter((v, i): v is number => v !== null && i * stride >= w.start && i * stride < w.end);
  const A = take(refWin), B = take(cur);
  if (A.length < 5 || B.length < 5) return <div className="muted">Too few sampled rows in a window to draw {name}.</div>;
  const all = [...A, ...B], lo = Math.min(...all), hi = Math.max(...all), span = hi - lo || 1, K = 24;
  const hist = (v: number[]) => { const c = new Array(K).fill(0); v.forEach((x) => c[Math.min(K - 1, Math.floor(((x - lo) / span) * K))]++); return c.map((k) => k / v.length); };
  const ha = hist(A), hb = hist(B), top = Math.max(...ha, ...hb);
  const W = 420, H = 150, L = 8, T = 6, Bm = 22, bw = (W - 2 * L) / K;
  const bar = (h: number[], color: string, op: number) => h.map((d, i) => (
    <rect key={i} x={L + i * bw + 1} y={T + (1 - d / top) * (H - T - Bm)} width={bw - 2} height={(d / top) * (H - T - Bm)} fill={color} opacity={op} rx={1.5} />));
  return (
    <figure style={{ margin: 0 }} data-testid="distribution">
      <figcaption className="mono" style={{ marginBottom: 4 }}>{name}</figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", display: "block" }} role="img" aria-label={`Distribution of ${name}: reference vs current window`}>
        {bar(ha, "var(--chart-ref)", 0.55)}{bar(hb, "var(--chart-2)", 0.6)}
        <line className="axis-line" x1={L} x2={W - L} y1={H - Bm} y2={H - Bm} stroke="var(--line)" />
        <text x={L} y={H - 6} fontSize={11.5} fill="var(--ink-2)">{fmt(lo, 2)}</text>
        <text x={W - L} y={H - 6} fontSize={11.5} fill="var(--ink-2)" textAnchor="end">{fmt(hi, 2)}</text>
      </svg>
      <div className="legend" style={{ marginTop: 2 }}>
        <span><i style={{ width: 12, height: 12, background: "var(--chart-ref)", opacity: 0.7, display: "inline-block" }} />reference ({A.length} sampled rows)</span>
        <span><i style={{ width: 12, height: 12, background: "var(--chart-2)", opacity: 0.7, display: "inline-block" }} />current ({B.length})</span>
      </div>
    </figure>
  );
}
