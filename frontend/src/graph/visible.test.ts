import { describe, expect, it } from "vitest";
import type { GraphEdge, GraphNode, ProcessGraph } from "../types/graph";
import {
  expandOneLevel,
  flatGraph,
  topEdges,
  hierarchyGraph,
  levelGraph,
  representative,
  parentMap,
  subprocessPath,
} from "./visible";

// start -> A -> B -> C -> end, with B -> A loop.  Hierarchy: sp::1 = {A, sp::1.1}, sp::1.1 = {B}; C top level.
const node = (id: string, type: GraphNode["type"], parent: string | null = null, frequency = 10): GraphNode => ({
  id, label: id, type, parent, frequency, depth: 0, meta: {},
});
const edge = (source: string, target: string, frequency: number): GraphEdge => ({
  id: `${source}->${target}`, source, target, frequency, kind: "flow", weight: null,
});
const G: ProcessGraph = {
  dataset_id: "t",
  view: "decomposed",
  nodes: [
    node("__start__", "start"),
    node("sp::1", "subprocess"),
    node("A", "activity", "sp::1"),
    node("sp::1.1", "subprocess", "sp::1"),
    node("B", "activity", "sp::1.1"),
    node("C", "activity"),
    node("__end__", "end"),
  ],
  edges: [edge("__start__", "A", 10), edge("A", "B", 12), edge("B", "A", 2), edge("B", "C", 7), edge("A", "C", 3), edge("C", "__end__", 10)],
  hierarchy: { roots: ["sp::1"], children: { "sp::1": ["A", "sp::1.1"], "sp::1.1": ["B"] } },
  views: {
    root: {
      id: "root", label: "Top level", node_ids: ["__start__", "sp::1", "C", "__end__"],
      edges: [{ ...edge("sp::1", "C", 10), kind: "aggregated" }],
      metrics: { num_nodes: 2, num_edges: 1, density: 0.25 },
    },
  },
  metrics: {
    num_nodes: 5, num_edges: 6, num_activities: 3, density: 0.3, num_subprocesses: 2, hierarchy_depth: 2,
    top_level_nodes: 2, top_level_edges: 1, max_nodes_per_view: 2, max_edges_per_view: 1, modularity: null, crossing_edges: null,
    crossing_share: null, crossing_frequency_share: null, avg_clicks_to_activity: 1.5,
  },
  log_summary: null,
  params: null,
  warnings: [],
};

const edgeMap = (g: ReturnType<typeof hierarchyGraph>) =>
  Object.fromEntries(g.edges.map((e) => [`${e.source}->${e.target}`, e.frequency]));

describe("hierarchyGraph", () => {
  it("fully collapsed shows top level with summed edges", () => {
    const g = hierarchyGraph(G, new Set());
    expect(g.nodes.map((n) => n.id)).toEqual(["__start__", "sp::1", "C", "__end__"]);
    expect(g.nodes.find((n) => n.id === "sp::1")?.collapsed).toBe(true);
    // A->C (3) + B->C (7) merge; A<->B are internal and disappear
    expect(edgeMap(g)).toEqual({ "__start__->sp::1": 10, "sp::1->C": 10, "C->__end__": 10 });
    expect(g.edges.find((e) => e.target === "C")?.aggregated).toBe(true);
  });

  it("expanding one level shows children inside a compound node", () => {
    const g = hierarchyGraph(G, new Set(["sp::1"]));
    expect(g.nodes.find((n) => n.id === "A")?.parent).toBe("sp::1");
    expect(g.nodes.find((n) => n.id === "sp::1")?.collapsed).toBe(false);
    expect(g.nodes.some((n) => n.id === "B")).toBe(false);
    expect(edgeMap(g)).toEqual({
      "__start__->A": 10, "A->sp::1.1": 12, "sp::1.1->A": 2, "sp::1.1->C": 7, "A->C": 3, "C->__end__": 10,
    });
  });

  it("fully expanded equals the flat DFG edges", () => {
    const g = hierarchyGraph(G, new Set(["sp::1", "sp::1.1"]));
    expect(edgeMap(g)).toEqual(edgeMap(flatGraph(G)));
    expect(g.edges.every((e) => !e.aggregated)).toBe(true);
  });

  it("a child stays hidden while an ancestor is collapsed", () => {
    const g = hierarchyGraph(G, new Set(["sp::1.1"]));
    expect(g.nodes.some((n) => n.id === "B")).toBe(false);
    expect(representative("B", parentMap(G), new Set(["sp::1.1"]))).toBe("sp::1");
  });

  it("conserves total frequency of edges leaving start", () => {
    for (const exp of [new Set<string>(), new Set(["sp::1"]), new Set(["sp::1", "sp::1.1"])]) {
      const out = hierarchyGraph(G, exp).edges.filter((e) => e.source === "__start__");
      expect(out.reduce((s, e) => s + e.frequency, 0)).toBe(10);
    }
  });
});

describe("LLM names", () => {
  it("marks subprocesses named by the LLM, never activities", () => {
    const g2: ProcessGraph = {
      ...G,
      nodes: G.nodes.map((n) => (n.id === "sp::1" ? { ...n, meta: { naming: "llm" } } : n.id === "A" ? { ...n, meta: { naming: "llm" } } : n)),
    };
    const vis = hierarchyGraph(g2, new Set(["sp::1"]));
    expect(vis.nodes.find((n) => n.id === "sp::1")?.llmNamed).toBe(true);
    expect(vis.nodes.find((n) => n.id === "A")?.llmNamed).toBe(false);
    expect(vis.nodes.find((n) => n.id === "sp::1.1")?.llmNamed).toBe(false);
  });
});

describe("helpers", () => {
  it("flatGraph drops subprocess nodes", () => {
    expect(flatGraph(G).nodes.map((n) => n.id)).toEqual(["__start__", "A", "B", "C", "__end__"]);
  });
  it("levelGraph uses backend views", () => {
    const g = levelGraph(G, "root");
    expect(g.nodes.map((n) => n.id)).toEqual(["__start__", "sp::1", "C", "__end__"]);
    expect(edgeMap(g)).toEqual({ "sp::1->C": 10 });
  });
  it("expandOneLevel opens visible collapsed subprocesses only", () => {
    const once = expandOneLevel(G, new Set());
    expect([...once]).toEqual(["sp::1"]);
    expect([...expandOneLevel(G, once)].sort()).toEqual(["sp::1", "sp::1.1"]);
  });
  it("subprocessPath", () => {
    expect(subprocessPath(G, "sp::1.1")).toEqual(["sp::1", "sp::1.1"]);
    expect(subprocessPath(G, "root")).toEqual([]);
  });

  it("topEdges keeps the most frequent edges and every node", () => {
    const g = {
      nodes: flatGraph(G).nodes,
      edges: [
        { id: "e1", source: "A", target: "B", frequency: 5, aggregated: false },
        { id: "e2", source: "B", target: "C", frequency: 9, aggregated: false },
        { id: "e3", source: "A", target: "C", frequency: 1, aggregated: false },
        { id: "e4", source: "C", target: "A", frequency: 5, aggregated: false },
      ],
    };
    const cap = topEdges(g, 3);
    expect(cap.graph.edges.map((e) => e.id)).toEqual(["e2", "e1", "e4"]); // tie 5/5 broken by id
    expect(cap.graph.nodes).toHaveLength(g.nodes.length);
    expect([cap.shown, cap.total]).toEqual([3, 4]);
    expect(cap.frequencyShare).toBeCloseTo(19 / 20);
    expect(topEdges(g, 10).graph).toBe(g); // under the limit: unchanged
  });

  it("topEdges never cuts off a rare activity", () => {
    const flat = flatGraph(G);
    const rare = { ...flat.nodes[1], id: "R", label: "R" };
    const link = (source: string, target: string) => ({ id: `${source}->${target}`, source, target, frequency: 1, aggregated: false });
    const cap = topEdges({ nodes: [...flat.nodes, rare], edges: [...flat.edges, link("B", "R"), link("R", "C")] }, 6);
    const ids = cap.graph.edges.map((e) => e.id);
    expect(ids).toContain("B->R");
    expect(ids).toContain("R->C");
    expect(cap.shown).toBe(6);
  });
});
