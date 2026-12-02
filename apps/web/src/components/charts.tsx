import { useRef, useState } from "react";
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

/** One variable, one y-axis. Optional shaded row windows (reference / current). Hover shows the sampled row and value. */
export function TimeSeries({ name, values, stride, windows, height = 260 }: {
  name: string; values: Series; stride: number; height?: number;
  windows?: { label: string; start: number; end: number; color: string }[];
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [hover, setHover] = useState<number | null>(null);
  const e = extent(values);
  const W = 900, H = height, L = 56, R = 12, T = 12, B = 30;
  if (!e || values.length < 2) return <div className="empty">No numeric samples for {name}.</div>;
  const [lo, hi] = e;
  const pad = (hi - lo) * 0.06, a = lo - pad, b = hi + pad;
  const n = values.length;
  const x = (i: number) => L + (i / (n - 1)) * (W - L - R);
  const xr = (row: number) => L + (row / stride / (n - 1)) * (W - L - R);
  const y = (v: number) => T + (1 - (v - a) / (b - a)) * (H - T - B);
  const segs: string[][] = [[]];
  values.forEach((v, i) => (v === null ? segs.push([]) : segs[segs.length - 1].push(`${x(i).toFixed(1)},${y(v).toFixed(1)}`)));
  const yt = Array.from({ length: 5 }, (_, i) => a + ((b - a) * i) / 4);
  const xt = Array.from({ length: 5 }, (_, i) => Math.round(((n - 1) * i) / 4));
  const hv = hover !== null ? values[hover] : null;
  return (
    <div className="chart" ref={ref} data-testid="timeseries">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${name} over rows, every ${stride}th row shown`}
           onMouseMove={(ev) => {
             const r = ev.currentTarget.getBoundingClientRect();
             const px = ((ev.clientX - r.left) / r.width) * W;
             setHover(Math.max(0, Math.min(n - 1, Math.round(((px - L) / (W - L - R)) * (n - 1)))));
           }} onMouseLeave={() => setHover(null)}>
        {windows?.map((w) => (
          <rect key={w.label} x={xr(w.start)} y={T} width={Math.max(0, xr(w.end) - xr(w.start))} height={H - T - B} fill={w.color} opacity={0.12} />
        ))}
        <g className="axis">
          {yt.map((t, i) => <g key={i}><line className="grid-line" x1={L} x2={W - R} y1={y(t)} y2={y(t)} /><text x={L - 8} y={y(t) + 4} textAnchor="end">{fmt(t, Math.abs(b - a) < 10 ? 2 : 1)}</text></g>)}
          {xt.map((i) => <text key={i} x={x(i)} y={H - 8} textAnchor="middle">{(i * stride).toLocaleString()}</text>)}
          <line className="axis-line" x1={L} x2={W - R} y1={H - B} y2={H - B} />
        </g>
        {segs.filter((s) => s.length > 1).map((s, i) => <polyline key={i} points={s.join(" ")} fill="none" stroke="var(--chart-1)" strokeWidth={1.6} strokeLinejoin="round" />)}
        {hover !== null && hv !== null && (
          <g><line x1={x(hover)} x2={x(hover)} y1={T} y2={H - B} stroke="var(--ink-2)" strokeDasharray="3 3" />
            <circle cx={x(hover)} cy={y(hv)} r={5} fill="var(--chart-1)" stroke="var(--white)" strokeWidth={2} /></g>
        )}
      </svg>
      {hover !== null && hv !== null && (
        <div className="chart-tip" style={{ left: `${(x(hover) / W) * 100}%`, top: (y(hv) / H) * 100 + "%" }}>row {(hover * stride).toLocaleString()} · {name} {fmt(hv, 3)}</div>
      )}
      <div className="muted" style={{ fontSize: 12.5 }}>
        x: dataset row · every {stride === 1 ? "row" : `${stride}th row`} shown, gaps are missing values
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
