/**
 * Pure functions that turn a ProcessGraph into what is drawn on screen.
 *
 * Three ways to look at the same ProcessGraph:
 *  - flatGraph:      the "before" view, i.e. the plain DFG of leaf activities.
 *  - hierarchyGraph: interactive zoom. Collapsed subprocesses are single nodes,
 *                    expanded ones are compound boxes. Edges come from the leaf
 *                    DFG: each endpoint is mapped to its visible representative
 *                    and frequencies are summed (abstraction, method step 4).
 *  - levelGraph:     one hierarchy level at a time, using the backend's
 *                    per-view DFGs (log projection, FlexHMiner).
 *
 * Sources: an interactive UI where the user picks the level of detail of a
 * clustered process graph -> Patent US 12,591,599. Hierarchy = activity tree
 * -> FlexHMiner (Lu et al. 2020).
 * ADDED by us: the edge aggregation for mixed expanded/collapsed states (each
 * leaf endpoint mapped to its outermost collapsed ancestor), so any
 * combination of open and closed subprocesses shows consistent frequencies.
 */
import type { GraphNode, NodeType, ProcessGraph } from "../types/graph";

export interface VisNode {
  id: string;
  label: string;
  type: NodeType;
  /** Compound parent (only set for children of an expanded subprocess). */
  parent?: string;
  frequency: number;
  /** True for a subprocess that is drawn as a single (collapsed) node. */
  collapsed: boolean;
  numActivities?: number;
}

export interface VisEdge {
  id: string;
  source: string;
  target: string;
  frequency: number;
  /** True if the edge merges several leaf edges or touches a collapsed node. */
  aggregated: boolean;
}

export interface VisibleGraph {
  nodes: VisNode[];
  edges: VisEdge[];
}

type ParentMap = Map<string, string | null>;

export function parentMap(graph: ProcessGraph): ParentMap {
  return new Map(graph.nodes.map((n) => [n.id, n.parent]));
}

/** Ancestors of `id`, ordered from the top level down to the direct parent. */
export function ancestors(id: string, parentOf: ParentMap): string[] {
  const out: string[] = [];
  let cur = parentOf.get(id) ?? null;
  while (cur !== null) {
    out.push(cur);
    cur = parentOf.get(cur) ?? null;
  }
  return out.reverse();
}

/** The node that stands for `id` on screen: its outermost collapsed ancestor, or itself. */
export function representative(id: string, parentOf: ParentMap, expanded: ReadonlySet<string>): string {
  for (const a of ancestors(id, parentOf)) if (!expanded.has(a)) return a;
  return id;
}

function toVisNode(n: GraphNode, collapsed: boolean, parent?: string): VisNode {
  const numActivities = typeof n.meta?.num_activities === "number" ? (n.meta.num_activities as number) : undefined;
  return { id: n.id, label: n.label, type: n.type, parent, frequency: n.frequency, collapsed, numActivities };
}

export function hierarchyGraph(graph: ProcessGraph, expanded: ReadonlySet<string>): VisibleGraph {
  const parentOf = parentMap(graph);
  const nodes: VisNode[] = [];
  for (const n of graph.nodes) {
    if (!ancestors(n.id, parentOf).every((a) => expanded.has(a))) continue;
    const collapsed = n.type === "subprocess" && !expanded.has(n.id);
    nodes.push(toVisNode(n, collapsed, n.parent ?? undefined));
  }

  const merged = new Map<string, VisEdge>();
  for (const e of graph.edges) {
    if (e.kind !== "flow") continue;
    const s = representative(e.source, parentOf, expanded);
    const t = representative(e.target, parentOf, expanded);
    const changed = s !== e.source || t !== e.target;
    if (s === t && changed) continue; // edge inside a collapsed subprocess
    const key = `${s}->${t}`;
    const prev = merged.get(key);
    if (prev) {
      prev.frequency += e.frequency;
      prev.aggregated = true;
    } else {
      merged.set(key, { id: `vis:${key}`, source: s, target: t, frequency: e.frequency, aggregated: changed });
    }
  }
  return { nodes, edges: [...merged.values()] };
}

export function flatGraph(graph: ProcessGraph): VisibleGraph {
  return {
    nodes: graph.nodes.filter((n) => n.type !== "subprocess").map((n) => toVisNode(n, false)),
    edges: graph.edges
      .filter((e) => e.kind === "flow")
      .map((e) => ({ id: e.id, source: e.source, target: e.target, frequency: e.frequency, aggregated: false })),
  };
}

export function levelGraph(graph: ProcessGraph, viewId: string): VisibleGraph {
  const view = graph.views[viewId];
  if (!view) return { nodes: [], edges: [] };
  const byId = new Map(graph.nodes.map((n) => [n.id, n]));
  return {
    nodes: view.node_ids
      .map((id) => byId.get(id))
      .filter((n): n is GraphNode => n !== undefined)
      .map((n) => toVisNode(n, n.type === "subprocess")),
    edges: view.edges.map((e) => ({
      id: e.id,
      source: e.source,
      target: e.target,
      frequency: e.frequency,
      aggregated: e.source.startsWith("sp::") || e.target.startsWith("sp::"),
    })),
  };
}

export function subprocessIds(graph: ProcessGraph): string[] {
  return graph.nodes.filter((n) => n.type === "subprocess").map((n) => n.id);
}

/** Expand every subprocess that is currently visible and collapsed. */
export function expandOneLevel(graph: ProcessGraph, expanded: ReadonlySet<string>): Set<string> {
  const next = new Set(expanded);
  for (const n of hierarchyGraph(graph, expanded).nodes) if (n.collapsed) next.add(n.id);
  return next;
}

/** Path of subprocess ids from the top level down to (and including) `id`. */
export function subprocessPath(graph: ProcessGraph, id: string): string[] {
  if (id === "root") return [];
  return [...ancestors(id, parentMap(graph)), id];
}
