import { useState, type ReactNode } from "react";

export function Panel({ title, actions, children, className = "" }: {
  title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string;
}) {
  return (
    <section className={`panel ${className}`}>
      {(title || actions) && (
        <div className="panel-head">
          {title && <h2>{title}</h2>}
          {actions && <div className="row">{actions}</div>}
        </div>
      )}
      {children}
    </section>
  );
}

export function Stat({ label, value, sub }: { label: string; value: ReactNode; sub?: ReactNode }) {
  return (
    <div className="panel">
      <div className="stat-label">{label}</div>
      <div className="stat-value">{value}</div>
      {sub && <div className="stat-sub">{sub}</div>}
    </div>
  );
}

const TONE: Record<string, { tone: string; icon: string }> = {
  PASS: { tone: "good", icon: "✓" }, STABLE: { tone: "good", icon: "✓" }, SUCCESS: { tone: "good", icon: "✓" },
  IDENTIFIED: { tone: "good", icon: "✓" }, ESTIMATED: { tone: "good", icon: "✓" }, ok: { tone: "good", icon: "✓" },
  WARNING: { tone: "warning", icon: "!" }, CHANGE_DETECTED: { tone: "serious", icon: "△" },
  INSUFFICIENT_DATA: { tone: "serious", icon: "○" }, INSUFFICIENT_INFORMATION: { tone: "serious", icon: "○" },
  UNSUPPORTED: { tone: "serious", icon: "⊘" }, FAIL: { tone: "critical", icon: "✕" }, OFFLINE: { tone: "critical", icon: "✕" },
  supported: { tone: "good", icon: "✓" }, proposed: { tone: "neutral", icon: "?" }, contested: { tone: "warning", icon: "!" },
  recommended: { tone: "good", icon: "✓" }, needs_input: { tone: "warning", icon: "?" }, abstained: { tone: "serious", icon: "⊘" },
  unidentified: { tone: "serious", icon: "⊘" }, completed: { tone: "good", icon: "✓" },
  needs_acceptance: { tone: "warning", icon: "?" }, failed: { tone: "critical", icon: "✕" }, skipped: { tone: "neutral", icon: "–" },
  warning: { tone: "warning", icon: "!" }, OK: { tone: "good", icon: "✓" }, UNSTABLE: { tone: "serious", icon: "~" },
  slope_differs: { tone: "warning", icon: "≠" }, no_detectable_difference: { tone: "neutral", icon: "=" },
  inconclusive: { tone: "neutral", icon: "?" }, superseded: { tone: "neutral", icon: "↷" }, invalidated: { tone: "critical", icon: "✕" },
};

/** Status shown as icon + label + color, never color alone. */
export function StatusBadge({ status }: { status: string | null | undefined }) {
  if (!status) return <span className="badge neutral">— not run</span>;
  const t = TONE[status] ?? { tone: "neutral", icon: "•" };
  return <span className={`badge ${t.tone}`} data-status={status}>{t.icon} {status.replace(/_/g, " ")}</span>;
}

export function Button({ children, onClick, primary, disabled, busy, title }: {
  children: ReactNode; onClick: () => void; primary?: boolean; disabled?: boolean; busy?: boolean; title?: string;
}) {
  const off = disabled || busy;
  return (
    <button
      type="button"
      className={`btn${primary ? " primary" : ""}`}
      aria-disabled={off ? "true" : undefined}
      aria-busy={busy ? "true" : undefined}
      title={title}
      onClick={() => { if (!off) onClick(); }}
    >
      {busy && <span className="spinner" aria-hidden />}
      {children}
    </button>
  );
}

export function Callout({ tone = "info", title, children }: { tone?: "info" | "warning" | "critical"; title: ReactNode; children?: ReactNode }) {
  return (
    <div className={`callout ${tone}`} role={tone === "info" ? "note" : "alert"}>
      <strong>{title}</strong>
      {children}
    </div>
  );
}

/** Prominent, never-dismissable statement of the setpoint-exogeneity assumption. */
export function ExogeneityBanner({ active }: { active: boolean }) {
  if (!active) return null;
  return (
    <Callout tone="warning" title="Assumption in force: setpoints are exogenous">
      <span data-testid="exogeneity-banner">
        This analysis assumes <code>machine_load_setpoint</code> and <code>coolant_setpoint</code> have <b>no observed or
        latent causes</b>. It is background knowledge you supplied, not a finding from the data. If anything in the plant
        sets or influences these setpoints (operators reacting to temperature, upstream control loops), effects reported
        from them can be biased.
      </span>
    </Callout>
  );
}

export function ErrorText({ error }: { error: string | null }) {
  return error ? <p className="error" role="alert">{error}</p> : null;
}

export function List({ items, empty = "None." }: { items: string[]; empty?: string }) {
  if (!items.length) return <p className="muted">{empty}</p>;
  return <ul className="plain">{items.map((s, i) => <li key={i}>{s}</li>)}</ul>;
}

export function KV({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="kv">
      {rows.map(([k, v]) => [<dt key={`${k}-k`}>{k}</dt>, <dd key={`${k}-v`}>{v ?? "—"}</dd>])}
    </dl>
  );
}

/** Formats a backend-supplied number for display. Never derives new quantities. */
export function fmt(x: number | null | undefined, digits = 4): string {
  if (x === null || x === undefined || Number.isNaN(x)) return "—";
  const a = Math.abs(x);
  if (a !== 0 && (a >= 1e5 || a < 1e-3)) return x.toExponential(3);
  return x.toFixed(digits);
}

/** Async action helper: tracks busy state and the backend's error message. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function run<T>(fn: () => Promise<T>): Promise<T | undefined> {
    setBusy(true);
    setError(null);
    try {
      return await fn();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      return undefined;
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, run, setError };
}
