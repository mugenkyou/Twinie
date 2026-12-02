import { useState } from "react";
import type { DiscoveryResult } from "../api/types";
import { PagGraph, edgeClass, edgeSummary, markMeaning } from "../components/PagGraph";
import { Button, Callout, ExogeneityBanner, KV, List, Panel, StatusBadge } from "../components/ui";
import { useSession } from "../state";

export function GraphExplorer({ discovery }: { discovery: DiscoveryResult }) {
  const [node, setNode] = useState<string | null>(null);
  const [edgeIdx, setEdgeIdx] = useState<number | null>(null);
  const rep = discovery.report;
  const edge = edgeIdx === null ? null : rep.edges[edgeIdx];
  const counts = rep.edges.reduce<Record<string, number>>((m, e) => ({ ...m, [edgeClass(e)]: (m[edgeClass(e)] ?? 0) + 1 }), {});
  const shown = rep.edges.map((e, i) => [e, i] as const).filter(([e]) => !node || e.source === node || e.target === node);

  return (
    <div className="stack">
      <ExogeneityBanner active={discovery.setpoint_exogeneity_assumed} />
      <div className="grid cols-3">
        <Panel title={`${rep.algorithm === "pc" ? "CPDAG" : "PAG"} · ${rep.variables.length} variables · ${rep.edges.length} edges`} className="span-2">
          {rep.status !== "SUCCESS" ? <Callout tone="warning" title="Discovery did not produce a graph">{rep.reason}</Callout> : (
            <PagGraph variables={rep.variables} edges={rep.edges} algorithm={rep.algorithm}
                      selectedNode={node} selectedEdge={edgeIdx} onSelectNode={setNode} onSelectEdge={setEdgeIdx} />
          )}
          <p className="muted">Only <b>definite</b> edges carry a direction. A circle endpoint means the data could not determine that
            end, and Twinie never draws it as an arrow. Edges are statistical-graphical claims under the listed assumptions,
            not verified physical mechanisms.</p>
        </Panel>
        <div className="stack">
          <Panel title="Edge summary">
            <KV rows={[
              ["Definite direction", counts.definite ?? 0],
              ["Uncertain endpoint", counts.uncertain ?? 0],
              ["Latent common cause", counts.bidirected ?? 0],
              ["Undirected", counts.undirected ?? 0],
            ]} />
          </Panel>
          {edge && (
            <Panel title="Selected edge" actions={<Button onClick={() => setEdgeIdx(null)}>Clear</Button>}>
              <div className="stack" data-testid="edge-detail">
                <code>{edge.notation}</code>
                <p>{edgeSummary(edge, rep.algorithm)}</p>
                <KV rows={[
                  [`At ${edge.source}`, `${edge.source_endpoint}: ${markMeaning(edge.source, edge.target, edge.source_endpoint, rep.algorithm)}`],
                  [`At ${edge.target}`, `${edge.target_endpoint}: ${markMeaning(edge.target, edge.source, edge.target_endpoint, rep.algorithm)}`],
                ]} />
              </div>
            </Panel>
          )}
          <Panel title={node ? `Edges at ${node}` : "All edges"} actions={node ? <Button onClick={() => setNode(null)}>Show all</Button> : undefined}>
            <div className="table-wrap" style={{ maxHeight: 300 }}>
              <table data-testid="edge-table"><tbody>
                {shown.map(([e, i]) => (
                  <tr key={i} className="clickable" onClick={() => setEdgeIdx(i)}>
                    <td className="mono">{e.notation}</td><td className="muted">{edgeClass(e)}</td>
                  </tr>
                ))}
              </tbody></table>
            </div>
          </Panel>
        </div>
      </div>
      <div className="grid cols-2">
        <Panel title="Discovery assumptions"><List items={rep.assumptions} /></Panel>
        <Panel title="Discovery limitations"><List items={rep.limitations} /></Panel>
      </div>
    </div>
  );
}

export function Graph() {
  const { s, go } = useSession();
  if (!s.discovery) return <Callout tone="info" title="No graph yet">Run causal discovery first.</Callout>;
  return (
    <>
      <div className="page-head">
        <div>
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
