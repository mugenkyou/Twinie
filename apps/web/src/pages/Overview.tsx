import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { Health, InvestigationSummary } from "../api/types";
import { Button, Callout, Panel, Stat, StatusBadge } from "../components/ui";
import { useSession } from "../state";

export function Overview({ onOpenInvestigation }: { onOpenInvestigation: (id: string) => void }) {
  const { s, go } = useSession();
  const [health, setHealth] = useState<Health | null>(null);
  const [offline, setOffline] = useState<string | null>(null);
  const [recent, setRecent] = useState<InvestigationSummary[]>([]);

  useEffect(() => {
    api.health().then(setHealth).catch((e) => setOffline(e.message));
    api.investigations().then((r) => setRecent(r.slice(0, 6))).catch(() => undefined);
  }, []);

  const ds = s.dataset;
  const q = ds ? s.quality[ds.dataset_id] ?? (ds.parent_dataset_id ? s.quality[ds.parent_dataset_id] : undefined) : undefined;
  const regimeKey = ds && (s.regime[ds.dataset_id] ? ds.dataset_id : ds.parent_dataset_id);
  const r = regimeKey ? s.regime[regimeKey] : undefined;

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Factory overview</h1>
          <p>Current dataset, monitoring status and the state of the causal analysis chain. Every value comes from the Twinie API.</p>
        </div>
        <Button primary onClick={() => go("telemetry")}>Load telemetry</Button>
      </div>
      {offline && <Callout tone="critical" title="API unreachable">{offline}</Callout>}
      <div className="grid cols-4">
        <Stat label="Engine" value={<StatusBadge status={health ? "ok" : offline ? "OFFLINE" : null} />}
              sub={health ? `${health.service} v${health.version}` : "checking…"} />
        <Stat label="Current dataset" value={<span className="mono" style={{ fontSize: 16 }}>{ds?.label ?? "none"}</span>}
              sub={ds ? `${ds.dataset_id}${ds.synthetic ? " · synthetic" : ""}` : "load simulator data or a CSV"} />
        <Stat label="Observations" value={ds ? ds.row_count.toLocaleString() : "—"} sub={ds ? `${ds.columns.length} variables` : undefined} />
        <Stat label="Data quality" value={<StatusBadge status={q?.status} />} sub={q ? `${q.n_issues} issue(s) on ${q.dataset_id}` : "not assessed"} />
      </div>
      <div className="grid cols-3" style={{ marginTop: 16 }}>
        <Panel title="Regime">
          <StatusBadge status={r?.report.status} />
          <p className="muted">
            {r ? `Rows [${r.reference_window.start}, ${r.reference_window.end}) vs [${r.current_window.start}, ${r.current_window.end}) of ${r.dataset_id}. ` +
                 (r.report.affected_variables.length ? `Affected: ${r.report.affected_variables.join(", ")}.` : "")
               : "Compare two windows on the Telemetry page. Twinie does not detect regime boundaries automatically."}
          </p>
        </Panel>
        <Panel title="Latest causal analysis">
          {s.discovery ? (
            <div className="stack">
              <div className="row"><span className="muted">Discovery</span><StatusBadge status={s.discovery.report.status} />
                <span className="mono">{s.discovery.config.algorithm}/{s.discovery.config.ci_test}</span></div>
              <div className="row"><span className="muted">Identification</span><StatusBadge status={s.identification?.identification.status} />
                {s.identification && <span className="mono">{s.identification.identification.treatment} → {s.identification.identification.outcome}</span>}</div>
              <div className="row"><span className="muted">Estimate</span><StatusBadge status={s.estimate?.estimate.status} /></div>
            </div>
          ) : <p className="muted">No discovery has been run in this session.</p>}
        </Panel>
        <Panel title="Recent investigations" actions={<Button onClick={() => go("history")}>All</Button>}>
          {recent.length ? (
            <table><tbody>
              {recent.map((i) => (
                <tr key={i.investigation_id} className="clickable" onClick={() => onOpenInvestigation(i.investigation_id)}>
                  <td>{i.title}</td><td><StatusBadge status={i.estimate_status ?? i.identification_status} /></td>
                </tr>
              ))}
            </tbody></table>
          ) : <p className="muted">None saved yet.</p>}
        </Panel>
      </div>
      <Callout tone="info" title="How to read Twinie">
        <ul>
          <li>An association in telemetry is not a cause. Twinie reports an effect only after the graph identifies it <i>and</i> the estimator's checks pass.</li>
          <li>When it cannot answer, it abstains and says why. An abstention is a result, not an error.</li>
          <li>The built-in simulator is synthetic. Nothing here has been validated on real equipment, and Twinie never operates equipment.</li>
        </ul>
      </Callout>
    </>
  );
}
