import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { DatasetPreview } from "../api/types";
import { TimeSeries } from "../components/charts";
import type { DiscoveryResult } from "../api/types";
import { PagGraph, edgeClass, edgeSummary, markMeaning } from "../components/PagGraph";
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
            <PagGraph variables={rep.variables} edges={rep.edges} algorithm={rep.algorithm}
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
                <p style={{ margin: 0 }}>{edgeSummary(edge, rep.algorithm)}</p>
                <KV rows={[
                  [`At ${edge.source}`, `${edge.source_endpoint}: ${markMeaning(edge.source, edge.target, edge.source_endpoint, rep.algorithm)}`],
                  [`At ${edge.target}`, `${edge.target_endpoint}: ${markMeaning(edge.target, edge.source, edge.target_endpoint, rep.algorithm)}`],
                ]} />
                <div className="callout"><strong>Cannot be inferred</strong>{cannot[edgeClass(edge)]}</div>
                <p className="muted" style={{ margin: 0 }}>Evidence: conditional-independence tests ({rep.algorithm.toUpperCase()}) under the assumptions below.</p>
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
