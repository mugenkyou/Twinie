import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { Capabilities, EventAlignment, EventSetSummary, Recommendation, SnapshotComparison, SnapshotSummary } from "../api/types";
import { Button, Callout, Empty, ErrorText, List, Panel, StatusBadge, fmt, toast, useAction } from "../components/ui";
import { useSession } from "../state";

function parseJsonInput(raw: string, label: string): unknown {
  try {
    return JSON.parse(raw);
  } catch {
    throw new Error(`${label} must be valid JSON.`);
  }
}

/** Each panel is one concept. Nothing here is evidence of cause: events are context, a graph difference is descriptive. */
function SpecificationPanel({ id }: { id: string }) {
  const [caps, setCaps] = useState<Capabilities | null>(null);
  const [text, setText] = useState("");
  const load = useAction(), save = useAction();
  const refresh = () => load.run(() => api.capabilities(id).then(setCaps));
  useEffect(() => { setCaps(null); refresh(); }, [id]);
  const attach = () => save.run(async () => {
    await api.attachSpecification(id, parseJsonInput(text, "Specification"));
    toast("Specification saved as a new version");
    await refresh();
  });
  return (
    <Panel title="Dataset specification" actions={caps?.spec_version ? <span className="badge neutral">version {caps.spec_version}</span> : undefined}>
      <div className="stack">
        <ErrorText error={load.error} />
        {caps && (
          <div className="scroll-x" data-testid="capabilities"><table>
            <thead><tr><th>Operation</th><th>Status</th><th>Why</th></tr></thead>
            <tbody>{Object.entries(caps.capabilities).map(([op, c]) => (
              <tr key={op}><td>{op.replace(/_/g, " ")}</td><td><StatusBadge status={c.status} /></td><td>{c.reasons.join(" ") || "—"}</td></tr>
            ))}</tbody>
          </table></div>
        )}
        {caps && <List items={caps.advisory} />}
        <p className="muted" style={{ margin: 0 }}>A specification is a declaration, not evidence. Roles are never inferred from variable names. SUPPORTED means runnable, not that an effect is identifiable.</p>
        <label className="field">Specification (JSON)
          <textarea rows={5} value={text} onChange={(e) => setText(e.target.value)} placeholder='{"name": "...", "variables": [...], "time": {...}}' />
        </label>
        <div className="row"><Button onClick={attach} busy={save.busy} disabled={!text.trim()}>Save specification</Button></div>
        <ErrorText error={save.error} />
      </div>
    </Panel>
  );
}

function EventsPanel({ id }: { id: string }) {
  const [sets, setSets] = useState<EventSetSummary[]>([]);
  const [source, setSource] = useState("");
  const [text, setText] = useState("");
  const [aligned, setAligned] = useState<EventAlignment | null>(null);
  const act = useAction();
  const refresh = () => api.eventSets(id).then(setSets).catch(() => undefined);
  useEffect(() => { setAligned(null); refresh(); }, [id]);
  return (
    <Panel title="Operational events">
      <div className="stack">
        <p className="muted" style={{ margin: 0 }}>Maintenance, alarms, setpoint changes and similar. They give context and possible leads. They are never added to the causal graph.</p>
        <label className="field">Source<input value={source} onChange={(e) => setSource(e.target.value)} placeholder="e.g. maintenance system export" /></label>
        <label className="field">Events (JSON list of {"{timestamp, kind, variable?}"})
          <textarea rows={4} value={text} onChange={(e) => setText(e.target.value)} />
        </label>
        <div className="row">
          <Button busy={act.busy} disabled={!source.trim() || !text.trim()}
            onClick={() => act.run(async () => {
              const parsed = parseJsonInput(text, "Events");
              if (!Array.isArray(parsed)) throw new Error("Events must be a JSON array.");
              await api.ingestEvents(id, source, parsed);
              toast("Events saved");
              await refresh();
            })}>Save events</Button>
        </div>
        <ErrorText error={act.error} />
        {sets.length === 0 ? <p className="muted" style={{ margin: 0 }}>No event sets for this dataset.</p> : (
          <div className="scroll-x"><table data-testid="event-sets">
            <thead><tr><th>Set</th><th>Source</th><th>Usable</th><th>Rejected</th><th>Duplicates</th><th /></tr></thead>
            <tbody>{sets.map((e) => (
              <tr key={e.event_set_id}><td className="mono">{e.event_set_id}</td><td>{e.source}</td><td>{e.event_count}</td><td>{e.rejected_count}</td><td>{e.duplicate_count}</td>
                <td><Button onClick={() => act.run(() => api.alignEvents(id, e.event_set_id).then(setAligned))}>Align to telemetry</Button></td></tr>
            ))}</tbody>
          </table></div>
        )}
        {aligned && (
          <div className="stack" data-testid="alignment">
            <p style={{ margin: 0 }}>{aligned.placed.length} placed, {aligned.outside_dataset.length} outside the data, {aligned.ambiguous_count} with an uncertain row,
              {" "}{aligned.rows_with_multiple_events.length} row(s) holding several events.</p>
            <Callout title="How to read this">{aligned.interpretation}</Callout>
          </div>
        )}
      </div>
    </Panel>
  );
}

function SnapshotsPanel({ id, reportId }: { id: string; reportId: string | null }) {
  const [list, setList] = useState<SnapshotSummary[]>([]);
  const [pick, setPick] = useState<string[]>([]);
  const [label, setLabel] = useState("");
  const [cmp, setCmp] = useState<SnapshotComparison | null>(null);
  const act = useAction();
  const refresh = () => api.snapshots(id).then(setList).catch(() => undefined);
  useEffect(() => { setCmp(null); setPick([]); refresh(); }, [id]);
  const toggle = (sid: string) => setPick((p) => (p.includes(sid) ? p.filter((x) => x !== sid) : [...p, sid].slice(-2)));
  return (
    <Panel title="Graph snapshots">
      <div className="stack">
        <p className="muted" style={{ margin: 0 }}>A snapshot freezes a discovered graph with its data, settings and assumptions. Snapshots are never edited.</p>
        <div className="row">
          <input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Label (optional)" aria-label="Snapshot label" />
          <Button busy={act.busy} disabled={!reportId} title={reportId ? undefined : "Run discovery first"}
            onClick={() => act.run(async () => { await api.createSnapshot(id, reportId!, label); setLabel(""); toast("Snapshot saved"); await refresh(); })}>
            Snapshot current graph</Button>
        </div>
        <ErrorText error={act.error} />
        {list.length === 0 ? <p className="muted" style={{ margin: 0 }}>No snapshots for this dataset.</p> : (
          <div className="scroll-x"><table data-testid="snapshots">
            <thead><tr><th>Compare</th><th>Snapshot</th><th>Label</th><th>Regime</th><th>Edges</th><th>Method</th></tr></thead>
            <tbody>{list.map((s) => (
              <tr key={s.snapshot_id}>
                <td><input type="checkbox" aria-label={`select ${s.snapshot_id}`} checked={pick.includes(s.snapshot_id)} onChange={() => toggle(s.snapshot_id)} /></td>
                <td className="mono">{s.snapshot_id}</td><td>{s.label ?? "—"}</td>
                <td>{s.regime.label ?? (s.regime.window ? `rows ${s.regime.window.start}–${s.regime.window.end}` : "whole dataset")}</td>
                <td>{s.edge_count}</td><td className="mono">{s.algorithm} / {s.ci_test}</td>
              </tr>
            ))}</tbody>
          </table></div>
        )}
        <div className="row">
          <Button disabled={pick.length !== 2} title="Select exactly two snapshots"
            onClick={() => act.run(() => api.compareSnapshots(pick[0], pick[1]).then(setCmp))}>Compare selected (first is the baseline)</Button>
        </div>
        {cmp && (
          <div className="stack" data-testid="comparison">
            <div className="row"><StatusBadge status={cmp.status} /></div>
            <p className="mono" style={{ margin: 0 }}>{Object.entries(cmp.counts).map(([k, v]) => `${k.replace(/_/g, " ")}: ${v}`).join(" · ")}</p>
            <List items={[...(cmp.reasons ?? []), ...(cmp.notes ?? [])]} />
            <div className="scroll-x"><table>
              <thead><tr><th>Edge</th><th>Change</th><th>Baseline</th><th>Other</th><th>Read with care</th></tr></thead>
              <tbody>{cmp.changes.filter((c) => c.change !== "unchanged" || c.uncertain).map((c) => (
                <tr key={c.variables.join()}>
                  <td>{c.variables.join(" – ")}</td><td>{c.change.replace(/_/g, " ")}{c.resolution ? ` (${c.resolution.replace(/_/g, " ")})` : ""}</td>
                  <td className="mono">{c.baseline ?? "—"}</td><td className="mono">{c.other ?? "—"}</td>
                  <td>{[c.uncertain ? "an endpoint is unresolved" : "", ...c.possible_explanations].filter(Boolean).join("; ") || "—"}</td>
                </tr>
              ))}</tbody>
            </table></div>
            <Callout tone="warning" title="A difference is not a mechanism change">{cmp.interpretation}</Callout>
          </div>
        )}
      </div>
    </Panel>
  );
}

function RecommendationPanel({ id, identificationId, treatment, outcome }: { id: string; identificationId: string | null; treatment: string; outcome: string }) {
  const [cands, setCands] = useState("");
  const [direction, setDirection] = useState<"decrease" | "increase">("decrease");
  const [minChange, setMinChange] = useState("");
  const [rec, setRec] = useState<Recommendation | null>(null);
  const [who, setWho] = useState("");
  const act = useAction();
  useEffect(() => { setRec(null); }, [id]);
  const ask = () => act.run(async () => {
    const candidates = cands.split(",").map((x) => x.trim()).filter(Boolean).map(Number);
    if (candidates.some((x) => !Number.isFinite(x))) throw new Error("Candidate values must be numbers.");
    setRec(await api.recommend(id, { treatment, outcome, candidates, goal: { direction, min_change: Number(minChange) }, identification_id: identificationId || undefined }));
  });
  const decide = (d: "approve" | "reject") => act.run(async () => {
    await api.decideRecommendation(rec!.recommendation_id, d, who);
    setRec(await api.getRecommendation(rec!.recommendation_id));
  });
  return (
    <Panel title="Intervention recommendation">
      <div className="stack">
        <p className="muted" style={{ margin: 0 }}>For <b>{treatment}</b> → <b>{outcome}</b>. Twinie recommends only effects it has identified. Simulator datasets give a labelled simulation experiment. It never executes anything.</p>
        {!identificationId && <Callout title="No identified effect in this session">Run identification on the Intervention page for a real-data recommendation. A simulator dataset still gives a simulation experiment.</Callout>}
        <div className="grid cols-3">
          <label className="field">Candidate values (up to 5, comma separated)<input value={cands} onChange={(e) => setCands(e.target.value)} placeholder="e.g. 24, 26, 28" /></label>
          <label className="field">Goal<select value={direction} onChange={(e) => setDirection(e.target.value as "decrease" | "increase")}><option value="decrease">decrease {outcome}</option><option value="increase">increase {outcome}</option></select></label>
          <label className="field">by at least<input value={minChange} onChange={(e) => setMinChange(e.target.value)} inputMode="decimal" placeholder="e.g. 2" /></label>
        </div>
        <div className="row"><Button primary busy={act.busy} disabled={!cands.trim() || !(Number(minChange) > 0)} onClick={ask}>Screen candidates</Button></div>
        <ErrorText error={act.error} />
        {rec && (
          <div className="stack" data-testid="recommendation">
            <p className="row" style={{ margin: 0 }}><StatusBadge status={rec.status} /> <span className="badge neutral">{rec.tier.replace(/_/g, " ")}</span> <span>{rec.visible_limits.tier_meaning}</span></p>
            {rec.evidence_class && <p className="muted" style={{ margin: 0 }}>Evidence {rec.evidence_class.replaceAll("_", " ")}</p>}
            <List items={rec.reasons} />
            <div className="scroll-x"><table>
              <thead><tr><th>Candidate</th><th>Step from {fmt(rec.baseline_value, 2)}</th><th>Evidence</th><th>Result</th></tr></thead>
              <tbody>{rec.candidates.map((c) => (
                <tr key={c.candidate}>
                  <td className="mono">{c.candidate}</td><td className="mono">{fmt(c.step, 2)}</td>
                  <td className="mono">{c.evidence?.effect !== undefined ? `${fmt(c.evidence.effect)} [${fmt(c.evidence.ci_lower)}, ${fmt(c.evidence.ci_upper)}]`
                    : c.evidence?.outcome_change !== undefined ? `${fmt(c.evidence.outcome_change)} (simulated)` : "—"}</td>
                  <td>{c.rejected_because.length ? `not allowed: ${c.rejected_because.join(" ")}` : (c.meets_goal ?? "—").replace(/_/g, " ")}{rec.selected?.candidate === c.candidate ? " ← selected" : ""}</td>
                </tr>
              ))}</tbody>
            </table></div>
            <Callout tone="warning" title="Needs a person">{rec.approval.policy}</Callout>
            {rec.status === "RECOMMENDED" && (
              <div className="row">
                <input value={who} onChange={(e) => setWho(e.target.value)} placeholder="Your name" aria-label="Decided by" />
                <Button disabled={!who.trim()} busy={act.busy} onClick={() => decide("approve")}>Record approval</Button>
                <Button disabled={!who.trim()} busy={act.busy} onClick={() => decide("reject")}>Record rejection</Button>
              </div>
            )}
            {(rec.approvals ?? []).map((a) => <p key={a.created_at} className="muted" style={{ margin: 0 }}>{a.decision} by {a.decided_by} (identity not verified; nothing was executed)</p>)}
          </div>
        )}
      </div>
    </Panel>
  );
}

export function Context() {
  const { s, go } = useSession();
  if (!s.dataset) return <Empty title="Load a dataset first" action={<Button primary onClick={() => go("telemetry")}>Go to Telemetry</Button>}>The specification, events, snapshots and recommendations all belong to one dataset.</Empty>;
  const id = s.dataset.dataset_id;
  const ident = s.identification;
  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <div className="eyebrow">Analysis</div>
          <h1>Data context</h1>
          <p>What was declared about this dataset, what happened on the plant, how the discovered graph has changed, and what can responsibly be done. These are separate things and are kept apart.</p>
        </div>
      </div>
      <SpecificationPanel id={id} />
      <EventsPanel id={id} />
      <SnapshotsPanel id={id} reportId={s.discovery?.report_id ?? null} />
      <RecommendationPanel id={id} identificationId={ident?.identification_id ?? null}
        treatment={ident?.identification.treatment ?? "coolant_setpoint"} outcome={ident?.identification.outcome ?? "temperature"} />
    </div>
  );
}
