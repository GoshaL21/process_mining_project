import { describe, expect, it } from "vitest";
import type { VisEdge, VisNode } from "./visible";
import { orderByFlow } from "./order";

const node = (id: string, type: VisNode["type"] = "activity", parent?: string): VisNode => ({
  id, label: id, type, parent, frequency: 1, collapsed: false, llmNamed: false,
});
const edge = (source: string, target: string, frequency: number): VisEdge => ({
  id: `${source}->${target}`, source, target, frequency, aggregated: false,
});
const ids = (nodes: VisNode[]) => nodes.map((n) => n.id);

describe("orderByFlow", () => {
  it("runs from start to end and lets only the rare direction of a loop point back", () => {
    const g = {
      nodes: [node("e", "end"), node("b"), node("a"), node("c"), node("s", "start")],
      edges: [edge("s", "a", 10), edge("a", "b", 12), edge("b", "a", 2), edge("b", "c", 10), edge("c", "e", 10)],
    };
    expect(ids(orderByFlow(g))).toEqual(["s", "a", "b", "c", "e"]);
  });

  it("keeps the start first when a subprocess sends more back than it receives", () => {
    // X -> Y is entered once from the start, Y -> X carries two edges back
    const g = {
      nodes: [node("Y", "subprocess"), node("y", "activity", "Y"), node("X", "subprocess"), node("x1", "activity", "X"), node("x2", "activity", "X"), node("s", "start"), node("e", "end")],
      edges: [edge("s", "x1", 100), edge("x1", "y", 100), edge("y", "x2", 55), edge("y", "x1", 60), edge("x2", "e", 55), edge("x1", "e", 45)],
    };
    const order = ids(orderByFlow(g));
    expect(order[0]).toBe("s");
    expect(order.at(-1)).toBe("e");
    expect(order.indexOf("X")).toBeLessThan(order.indexOf("Y"));
    expect(order.indexOf("X")).toBe(order.indexOf("x1") - 1); // parents before their children
  });

  it("keeps every node, connected or not", () => {
    const g = { nodes: [node("a"), node("b"), node("c")], edges: [edge("a", "a", 3)] };
    expect(ids(orderByFlow(g)).sort()).toEqual(["a", "b", "c"]);
  });
});
