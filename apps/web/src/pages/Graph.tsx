import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { DatasetPreview } from "../api/types";
import { TimeSeries } from "../components/charts";
import type { DiscoveryReport, DiscoveryResult } from "../api/types";
import { PagGraph, edgeClass, edgeSummary, markMeaning, orientationFor } from "../components/PagGraph";
import { Button, Callout, Disclosure, Empty, ExogeneityBanner, KV, List, Metric, Panel, StatusBadge } from "../components/ui";
import { useSession } from "../state";

export function GraphExplorer({ discovery, allowPreview = true }: { discovery: DiscoveryResult; allowPreview?: boolean }) {
  const [node, setNode] = useState<string | null>(null);
  const [edgeIdx, setEdgeIdx] = useState<number | null>(null);
  const rep = discovery.report;
  const edge = edgeIdx === null ? null : rep.edges[edgeIdx];
  const counts = rep.edges.reduce<Record<string, number>>((m, e) => ({ ...m, [edgeClass(e)]: (m[edgeClass(e)] ?? 0) + 1 }), {});
  const shown = rep.edges.map((e, i) => [e, i] as const).filter(([e]) => !node || e.source === node || e.target === node);

  const [prev, setPrev] = useState<DatasetPreview | null>(null);
  useEffect(() => {
    setPrev(null);
    if (!allowPreview) return;
    let alive = true;
    api.preview(discovery.dataset_id, 1, 400).then((p) => { if (alive) setPrev(p); }).catch(() => { if (alive) setPrev(null); });
    return () => { alive = false; };
  }, [discovery.dataset_id, allowPreview]);
  const rel = (v: string) => {
    const out: string[] = [], inc: string[] = [], other: string[] = [];
    for (const e of rep.edges) {
      if (e.source !== v && e.target !== v) continue;
      const o = e.source === v ? e.target : e.source;
      if (edgeClass(e) !== "definite") { other.push(`${e.notation}`); continue; }
      const tailAtV = (e.source === v ? e.source_endpoint : e.target_endpoint) === "TAIL";
      (tailAtV ? out : inc).push(o);
    }
    return { out, inc, other };
  };
  const ori = edge ? orientationFor(edge, rep.edge_orientations) : undefined;
  const cannot: Record<string, string> = {
    definite: "that the link is a verified physical mechanism, or that no latent common cause also acts on this pair.",
    uncertain: "which variable, if either, is the cause. A circle is not an arrow.",
    bidirected: "any direction between the two; the link is attributed to an unobserved common cause.",
    undirected: "any direction; only that the variables are adjacent.",
  };
  return (
    <div className="stack">
      <ExogeneityBanner active={discovery.setpoint_exogeneity_assumed} />
      <div className="main-side">
        <Panel title={`${rep.algorithm === "pc" ? "CPDAG" : "PAG"} · ${rep.variables.length} variables · ${rep.edges.length} edges`}>
          {rep.status !== "SUCCESS" ? <Callout tone="warning" title="Discovery did not produce a graph">{rep.reason}</Callout> : (
            <PagGraph variables={rep.variables} edges={rep.edges} algorithm={rep.algorithm} orientations={rep.edge_orientations}
                      selectedNode={node} selectedEdge={edgeIdx} onSelectNode={setNode} onSelectEdge={setEdgeIdx} />
          )}
          <p className="muted" style={{ marginBottom: 0 }}>Only <b>definite</b> edges carry a direction. A circle endpoint means the data could not determine that
            end, and Twinie never draws it as an arrow. Edges are statistical-graphical claims under the listed assumptions,
            not verified physical mechanisms.</p>
        </Panel>
        <div className="stack">
          <div className="grid cols-2" style={{ gap: 10 }}>
            <Metric label="Definite" value={counts.definite ?? 0} sub="directed" />
            <Metric label="Uncertain" value={counts.uncertain ?? 0} sub="circle endpoint" />
            <Metric label="Latent cause" value={counts.bidirected ?? 0} sub="bidirected" />
            <Metric label="Undirected" value={counts.undirected ?? 0} sub="adjacent only" />
          </div>
          {node && !edge && (() => { const r = rel(node); return (
            <Panel title={`Variable · ${node}`} actions={<Button onClick={() => setNode(null)}>Clear</Button>}>
              <div className="stack" data-testid="node-detail">
                <KV rows={[["Type", discovery ? (prev ? "numeric telemetry" : "—") : "—"], ["Definite causes of it", r.inc.join(", ") || "none"], ["Definite effects", r.out.join(", ") || "none"], ["Uncertain / other links", r.other.join(" · ") || "none"]]} />
                {prev?.series[node] && <TimeSeries name={node} values={prev.series[node]} stride={prev.series_stride} height={150} />}
                <p className="muted" style={{ margin: 0 }}>Only definite edges are listed as causes or effects. Uncertain links are shown with their notation.</p>
              </div>
            </Panel>); })()}
          {edge ? (
            <Panel title="Selected edge" actions={<Button onClick={() => setEdgeIdx(null)}>Clear</Button>}>
              <div className="stack" data-testid="edge-detail">
                <code style={{ fontSize: 15 }}>{edge.notation}</code>
                <span className="row"><span className={`badge ${edgeClass(edge) === "definite" ? "good" : "warning"}`}>{edgeClass(edge)}</span></span>
                <p style={{ margin: 0 }}>{edgeSummary(edge, rep.algorithm, ori)}</p>
                <KV rows={[
                  [`At ${edge.source}`, `${edge.source_endpoint}: ${markMeaning(edge.source, edge.target, edge.source_endpoint, rep.algorithm, ori?.bk_influenced_ends.includes("source"))}`],
                  [`At ${edge.target}`, `${edge.target_endpoint}: ${markMeaning(edge.target, edge.source, edge.target_endpoint, rep.algorithm, ori?.bk_influenced_ends.includes("target"))}`],
                  ...(ori ? [["Direction", ori.direction_status.replace("_", " ")] as [string, string],
                    ["Orientation source", ORIENTATION_TEXT[ori.orientation_source]] as [string, string]] : []),
                  ["Discovery method", `${rep.algorithm.toUpperCase()} with ${rep.ci_test}, alpha ${rep.alpha}, ${rep.n_rows_used} rows`],
                ]} />
                <div className="callout"><strong>Cannot be inferred</strong>{cannot[edgeClass(edge)]}</div>
                <p className="muted" style={{ margin: 0 }}>Evidence: conditional-independence tests under the assumptions below. Per-edge test statistics are not
                  available: constraint-based search returns only the final graph. A relationship identified here is a candidate for investigation, not a confirmed direct cause.</p>
              </div>
            </Panel>
          ) : <Empty title="Select an edge">Click an edge or a node in the graph to see what it does and does not tell you.</Empty>}
          <Panel title={node ? `Edges at ${node}` : "All edges"} actions={node ? <Button onClick={() => setNode(null)}>Show all</Button> : undefined}>
            <div className="table-wrap" style={{ maxHeight: 260 }}>
              <table data-testid="edge-table"><tbody>
                {shown.map(([e, i]) => (
                  <tr key={i} className={`clickable${i === edgeIdx ? " active" : ""}`} onClick={() => setEdgeIdx(i)}>
                    <td className="mono">{e.notation}</td><td className="muted">{edgeClass(e)}</td>
                  </tr>
                ))}
              </tbody></table>
            </div>
          </Panel>
        </div>
      </div>
      <GraphInterpretation rep={rep} />
      <Disclosure title="Reading the notation (PAG endpoints)" open>
        <ul className="plain">
          <li><code>A --&gt; B</code> definite: A is an ancestor of B (possibly indirect).</li>
          <li><code>A o-&gt; B</code>, <code>A o-o B</code> uncertain: at least one end is undetermined, so no causal claim.</li>
          <li><code>A &lt;-&gt; B</code>: a latent common cause is implied, neither causes the other.</li>
          <li><code>A --- B</code>: adjacent, orientation not determined.</li>
        </ul>
      </Disclosure>
      <div className="grid cols-2">
        <Disclosure title="Discovery assumptions" count={rep.assumptions.length}><List items={rep.assumptions} /></Disclosure>
        <Disclosure title="Discovery limitations" count={rep.limitations.length}><List items={rep.limitations} /></Disclosure>
      </div>
    </div>
  );
}

export function Graph() {
  const { s, go } = useSession();
  if (!s.discovery) return <Empty title="No graph yet" action={<Button primary onClick={() => go("discovery")}>Go to Discovery</Button>}>Run causal discovery first.</Empty>;
  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Analysis · 3</div>
          <h1>Causal graph explorer</h1>
          <p className="row"><StatusBadge status={s.discovery.report.status} />
            <span className="mono">{s.discovery.config.algorithm}/{s.discovery.config.ci_test} · {s.discovery.report_id} · model {s.model?.model_id}</span></p>
        </div>
        <Button primary onClick={() => go("intervention")}>Analyse an intervention →</Button>
      </div>
      <GraphExplorer discovery={s.discovery} />
    </>
  );
}

const ORIENTATION_TEXT: Record<string, string> = {
  observational: "learned from the data (same marks without background knowledge)",
  background_knowledge: "supplied by background knowledge; not independently learned from the data",
  unresolved: "unresolved: no direction established",
};

/** Density, direction provenance and the background-knowledge assumption, from the report's own fields. */
function GraphInterpretation({ rep }: { rep: DiscoveryReport }) {
  const n = rep.variables.length, possible = (n * (n - 1)) / 2;
  const os = rep.edge_orientations ?? [];
  const count = (k: string) => os.filter((o) => o.orientation_source === k).length;
  const obsPairs = new Set((rep.observational_edges ?? []).map((e) => [e.source, e.target].sort().join("|")));
  const nowPairs = new Set(rep.edges.map((e) => [e.source, e.target].sort().join("|")));
  const removed = [...obsPairs].filter((p) => !nowPairs.has(p)).map((p) => p.replace("|", " — "));
  const supplied = os.filter((o) => o.orientation_source === "background_knowledge");
  return (
    <Panel title="How to read this graph">
      <div className="stack" data-testid="graph-interpretation">
        <p style={{ margin: 0 }}>{rep.edges.length} of {possible} possible adjacencies are present. Every edge is a <b>candidate</b> relationship
          that survived the conditional-independence tests; adjacency does not mean a direct cause.
          {rep.ci_test === "fisherz_power" && " The power-aware test keeps an edge whenever it cannot rule it out, so this graph can contain adjacencies that a better-powered test would remove."}
          {rep.ci_test === "kci" && " KCI is conservative at small sample budgets and may omit real links."}
          {rep.edges.length > 0 && rep.edges.length / possible > 0.4 && " The graph is dense: treat it as a starting point that needs further investigation."}</p>
        {os.length > 0 && <KV rows={[["Learned from the data", count("observational")], ["Supplied by background knowledge", count("background_knowledge")],
          ["Unresolved direction", count("unresolved")]]} />}
        {rep.enforce_setpoint_tiers && <div className="callout" data-testid="bk-explanation"><strong>Background knowledge applied</strong>
          Variables declared exogenous (no observed or latent causes): {(rep.exogenous_variables?.length ? rep.exogenous_variables : ["machine_load_setpoint", "coolant_setpoint"]).join(", ")}.
          Constraint: no arrowhead may point into them, which orients their edges outward. {supplied.length} edge(s) have at least one mark supplied this way:
          {" "}{supplied.map((o) => `${o.source}–${o.target}`).join(", ") || "none"}. These directions were not independently discovered from the observational data.
          {removed.length > 0 && <> The constraint also removed {removed.join(", ")} (present without it).</>}</div>}
      </div>
    </Panel>
  );
}
