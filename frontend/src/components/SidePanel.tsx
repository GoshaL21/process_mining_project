/** Right panel: selected node (or an outline of the top level), before/after metrics, notes. */
import { formatCount } from "../format";
import { ROOT_VIEW_ID, type GraphMetrics, type GraphNode, type MetricsResponse, type ProcessGraph, type SubprocessMeta } from "../types/graph";
import { orderByFlow } from "../graph/order";
import { levelGraph } from "../graph/visible";
import { CloseIcon } from "./Icons";

interface Props {
  graph: ProcessGraph;
  metrics: MetricsResponse | null;
  selected: GraphNode | null;
  isExpanded: (id: string) => boolean;
  onToggle: (id: string) => void;
  onOpenLevel: (id: string) => void;
  onSelect: (id: string | null) => void;
  warnings: string[];
}

type Row = [label: string, key: keyof GraphMetrics, hint: string];
const GROUPS: { title: string; rows: Row[] }[] = [
  {
    title: "What you see at once",
    rows: [
      ["Nodes in top view", "top_level_nodes", "Activities and subprocesses visible at the top level."],
      ["Edges in top view", "top_level_edges", "Edges between them, without start and end."],
      ["Max nodes per view", "max_nodes_per_view", "Largest number of nodes seen at once."],
      ["Max edges per view", "max_edges_per_view", "Largest number of edges seen at once."],
      ["Avg. clicks to an activity", "avg_clicks_to_activity", "Subprocesses to expand before an activity is visible (0 = flat)."],
    ],
  },
  {
    title: "Quality of the split",
    rows: [
      ["Subprocesses", "num_subprocesses", "Number of subprocesses on all levels."],
      ["Hierarchy depth", "hierarchy_depth", "How deep subprocesses are nested."],
      ["Modularity", "modularity", "Quality of the top-level clusters (higher is better)."],
      ["Crossing edges", "crossing_edges", "Directly-follows edges between different subprocesses."],
      ["Crossing edges (share)", "crossing_share", "Share of edges that cross a subprocess boundary."],
      ["Crossing transitions", "crossing_frequency_share", "Share of all transitions (edge frequency) that cross a subprocess boundary."],
    ],
  },
  {
    title: "Full graph",
    rows: [
      ["Leaf nodes", "num_nodes", "All activities plus start and end; the same before and after."],
      ["Leaf edges", "num_edges", "All edges between leaf nodes; the same before and after."],
      ["Leaf density", "density", "Share of all possible edges that exist."],
    ],
  },
];

const SHARES = new Set<keyof GraphMetrics>(["crossing_share", "crossing_frequency_share"]);
const fmt = (v: unknown, key: keyof GraphMetrics) => {
  if (v === null || v === undefined) return "–";
  if (SHARES.has(key) && typeof v === "number") return `${(100 * v).toFixed(1)}%`;
  return String(v);
};

export default function SidePanel({ graph, metrics, selected, isExpanded, onToggle, onOpenLevel, onSelect, warnings }: Props) {
  const byId = new Map(graph.nodes.map((n) => [n.id, n]));

  const nodeList = (ids: string[], testId?: string) => (
    <ul className="nodes" data-testid={testId}>
      {ids.map((id) => {
        const n = byId.get(id);
        if (!n) return null;
        const isSubprocess = n.type === "subprocess";
        return (
          <li key={id}>
            <button className="node-link" onClick={() => onSelect(id)}>
              <span className={`swatch ${n.type}`} aria-hidden="true" />
              <span className="node-name">
                {n.label}
                {(n.meta as SubprocessMeta).naming === "llm" && " ✦"}
                {isSubprocess && <span className="visually-hidden"> (subprocess)</span>}
              </span>
              <span className="count">{formatCount(n.frequency)}</span>
            </button>
          </li>
        );
      })}
    </ul>
  );

  const inFlowOrder = (viewId: string) =>
    orderByFlow(levelGraph(graph, viewId))
      .filter((n) => n.type === "activity" || n.type === "subprocess")
      .map((n) => n.id);

  return (
    <>
      {selected ? (
        <SelectedNode {...{ graph, selected, isExpanded, onToggle, onOpenLevel, onSelect, byId, nodeList, inFlowOrder }} />
      ) : (
        <section>
          <h2>Top level</h2>
          <p className="hint">Select a node here or in the graph to see its details.</p>
          {nodeList(inFlowOrder(ROOT_VIEW_ID))}
        </section>
      )}

      {metrics && (
        <section>
          <h2>Before and after</h2>
          <table className="compare">
            <thead><tr><td /><th scope="col">Flat</th><th scope="col">Decomposed</th></tr></thead>
            {GROUPS.map(({ title, rows }) => (
              <tbody key={title}>
                <tr><th scope="rowgroup" colSpan={3}>{title}</th></tr>
                {rows.map(([label, key, hint]) => (
                  <tr key={key} title={hint}>
                    <th scope="row">{label}</th>
                    <td>{fmt(metrics.flat[key], key)}</td>
                    <td>{fmt(metrics.decomposed?.[key], key)}</td>
                  </tr>
                ))}
              </tbody>
            ))}
          </table>
          <details>
            <summary>What the metrics mean</summary>
            <dl className="glossary">
              {GROUPS.flatMap((g) => g.rows).map(([label, key, hint]) => (
                <div key={key}><dt>{label}</dt><dd>{hint}</dd></div>
              ))}
            </dl>
          </details>
        </section>
      )}

      {warnings.length > 0 && (
        <section className="warnings">
          <h2>Notes</h2>
          <ul>{warnings.map((w) => <li key={w}>{w}</li>)}</ul>
        </section>
      )}
    </>
  );
}

function SelectedNode({
  graph, selected, isExpanded, onToggle, onOpenLevel, onSelect, byId, nodeList, inFlowOrder,
}: Pick<Props, "graph" | "isExpanded" | "onToggle" | "onOpenLevel" | "onSelect"> & {
  selected: GraphNode;
  byId: Map<string, GraphNode>;
  nodeList: (ids: string[], testId?: string) => React.ReactNode;
  inFlowOrder: (viewId: string) => string[];
}) {
  const view = graph.views[selected.id];
  const children = selected.type === "subprocess" ? inFlowOrder(selected.id) : [];
  const meta = (selected.type === "subprocess" ? selected.meta : {}) as SubprocessMeta;
  const isLlm = meta.naming === "llm";
  const parent = selected.parent ? byId.get(selected.parent) : undefined;
  const typeName = { activity: "Activity", subprocess: "Subprocess", start: "Start of the process", end: "End of the process", gateway: "Gateway" }[selected.type];

  return (
    <section>
      <div className="heading-row">
        <h2 className="selected-label">
          {selected.label}
          {isLlm && (
            <span
              className="llm-badge"
              title={`Name generated by ${meta.llm_model ?? "the LLM"}${meta.llm_cached ? " (from cache)" : ""}. Without the LLM: "${meta.fallback_name ?? ""}"`}
            >
              ✦ LLM
            </span>
          )}
        </h2>
        <button className="icon-btn" onClick={() => onSelect(null)} aria-label="Clear selection" title="Clear selection"><CloseIcon /></button>
      </div>
      <p className="node-type"><span className={`swatch ${selected.type}`} aria-hidden="true" /> {typeName}</p>
      {isLlm && meta.short_description && <p className="description">{meta.short_description}</p>}
      {isLlm && meta.fallback_name && <p className="hint">Without LLM: {meta.fallback_name}</p>}

      <dl className="pairs">
        <div><dt>{selected.type === "start" || selected.type === "end" ? "Cases" : "Events"}</dt><dd>{formatCount(selected.frequency)}</dd></div>
        {parent && (
          <div><dt>Inside</dt><dd><button className="link" onClick={() => onSelect(parent.id)}>{parent.label}</button></dd></div>
        )}
        {view && selected.type === "subprocess" && (
          <>
            <div><dt>Inner nodes and edges</dt><dd>{view.metrics.num_nodes} and {view.metrics.num_edges}</dd></div>
            <div><dt>Inner density</dt><dd>{view.metrics.density}</dd></div>
          </>
        )}
      </dl>

      {selected.type === "subprocess" && (
        <>
          <div className="btn-row">
            <button className="btn" onClick={() => onToggle(selected.id)}>{isExpanded(selected.id) ? "Collapse" : "Expand"}</button>
            <button className="btn" onClick={() => onOpenLevel(selected.id)}>Open inner process</button>
          </div>
          {children.some((c) => byId.get(c)?.type === "subprocess") && (
            <>
              <h3>Direct children</h3>
              {nodeList(children)}
            </>
          )}
          {meta.activities && meta.activities.length > 0 && (
            <>
              <h3>Activities, most frequent first</h3>
              {nodeList(meta.activities.map((a) => `act::${a}`), "activity-list")}
            </>
          )}
        </>
      )}
    </section>
  );
}
