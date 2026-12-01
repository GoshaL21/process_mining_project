/** Right panel: selected node details, before/after metrics, log summary, notes. */
import type { GraphMetrics, GraphNode, MetricsResponse, ProcessGraph } from "../types/graph";

interface Props {
  graph: ProcessGraph | null;
  metrics: MetricsResponse | null;
  selected: GraphNode | null;
  isExpanded: (id: string) => boolean;
  onToggle: (id: string) => void;
  onOpenLevel: (id: string) => void;
  onSelect: (id: string) => void;
  warnings: string[];
}

type Row = [label: string, key: keyof GraphMetrics, hint: string];
const ROWS: Row[] = [
  ["Nodes in top view", "top_level_nodes", "Activities / subprocesses visible at the top level"],
  ["Edges in top view", "top_level_edges", "Edges between them (without start/end)"],
  ["Max nodes per view", "max_nodes_per_view", "Largest number of nodes seen at once"],
  ["Max edges per view", "max_edges_per_view", "Largest number of edges seen at once"],
  ["Subprocesses", "num_subprocesses", ""],
  ["Hierarchy depth", "hierarchy_depth", ""],
  ["Modularity", "modularity", "Quality of the top-level clusters (higher = better)"],
  ["Crossing edges", "crossing_edges", "DF edges between different subprocesses"],
  ["Leaf nodes", "num_nodes", "Incl. start/end; same before and after"],
  ["Leaf edges", "num_edges", ""],
  ["Leaf density", "density", ""],
];

const fmt = (v: unknown) => (v === null || v === undefined ? "–" : String(v));

export default function SidePanel({ graph, metrics, selected, isExpanded, onToggle, onOpenLevel, onSelect, warnings }: Props) {
  const byId = new Map(graph?.nodes.map((n) => [n.id, n]) ?? []);
  const view = selected && graph ? graph.views[selected.id] : undefined;
  const children = selected && graph ? graph.hierarchy.children[selected.id] ?? [] : [];

  return (
    <aside className="side right">
      {selected && (
        <section>
          <h3>Selected {selected.type}</h3>
          <p className="selected-label">{selected.label}</p>
          <table>
            <tbody>
              <tr><td>Frequency</td><td>{selected.frequency}</td></tr>
              {selected.parent && (
                <tr><td>Inside</td><td><a onClick={() => onSelect(selected.parent!)}>{byId.get(selected.parent)?.label}</a></td></tr>
              )}
              {view && <tr><td>Inner nodes / edges</td><td>{view.metrics.num_nodes} / {view.metrics.num_edges}</td></tr>}
              {view && <tr><td>Inner density</td><td>{view.metrics.density}</td></tr>}
            </tbody>
          </table>
          {selected.type === "subprocess" && (
            <>
              <div className="btn-row">
                <button onClick={() => onToggle(selected.id)}>{isExpanded(selected.id) ? "Collapse" : "Expand"}</button>
                <button onClick={() => onOpenLevel(selected.id)}>Open inner process</button>
              </div>
              <ul className="children">
                {children.map((c) => (
                  <li key={c}>
                    <a onClick={() => onSelect(c)}>{byId.get(c)?.type === "subprocess" ? "▸ " : ""}{byId.get(c)?.label ?? c}</a>
                  </li>
                ))}
              </ul>
            </>
          )}
        </section>
      )}

      {metrics && (
        <section>
          <h3>Before / after</h3>
          <table className="compare">
            <thead><tr><th /><th>Flat</th><th>Decomposed</th></tr></thead>
            <tbody>
              {ROWS.map(([label, key, hint]) => (
                <tr key={key} title={hint}>
                  <td>{label}</td>
                  <td>{fmt(metrics.flat[key])}</td>
                  <td>{fmt(metrics.decomposed?.[key])}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      {graph?.log_summary && (
        <section>
          <h3>Event log</h3>
          <table>
            <tbody>
              <tr><td>Cases</td><td>{graph.log_summary.num_cases}</td></tr>
              <tr><td>Events</td><td>{graph.log_summary.num_events}</td></tr>
              <tr><td>Activities</td><td>{graph.log_summary.num_activities}</td></tr>
              <tr><td>Variants</td><td>{graph.log_summary.num_variants}</td></tr>
            </tbody>
          </table>
        </section>
      )}

      {warnings.length > 0 && (
        <section className="warnings">
          <h3>Notes</h3>
          <ul>{warnings.map((w) => <li key={w}>{w}</li>)}</ul>
        </section>
      )}
    </aside>
  );
}
