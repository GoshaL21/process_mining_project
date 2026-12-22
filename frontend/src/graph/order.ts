/**
 * Reading order of the nodes: along the flow, from start to end.
 *
 * Processes contain loops, so some edges have to point backwards. ELK breaks
 * loops without looking at frequencies, which can put a whole subprocess to the
 * left of the start node. This order keeps the frequent transitions pointing
 * forward: the greedy heuristic of Eades, Lin & Smyth (1993) with edge
 * frequencies as weights, applied to the children of every subprocess.
 * ADDED by us: inside a loop, nodes entered from the left come first, so a
 * loop starts where the cases enter it.
 */
import type { VisibleGraph, VisNode } from "./visible";

type Weights = Map<string, Map<string, number>>;

const add = (w: Weights, from: string, to: string, f: number) => {
  if (!w.has(from)) w.set(from, new Map());
  w.get(from)!.set(to, (w.get(from)!.get(to) ?? 0) + f);
};

function orderSiblings(ids: string[], out: Weights, into: Weights): string[] {
  const left = new Set(ids);
  const placed = new Set<string>(); // on the left-hand side so far
  const sum = (w: Weights, id: string, among: Set<string>) =>
    [...(w.get(id) ?? [])].reduce((acc, [other, f]) => acc + (among.has(other) ? f : 0), 0);
  const last: string[] = [];
  /** Inside a loop: what still flows on, minus what comes back, plus what already arrived from the left. */
  const score = (id: string) => sum(out, id, left) - sum(into, id, left) + sum(into, id, placed);
  while (left.size > 0) {
    const rest = [...left];
    const sink = rest.find((id) => sum(out, id, left) === 0 && sum(into, id, left) > 0);
    const next =
      sink ?? rest.find((id) => sum(into, id, left) === 0) ?? rest.reduce((a, b) => (score(b) > score(a) ? b : a));
    left.delete(next);
    if (sink) last.unshift(next);
    else placed.add(next);
  }
  return [...placed, ...last];
}

/** The nodes of `g`, siblings sorted along the flow, parents before their children. */
export function orderByFlow(g: VisibleGraph): VisNode[] {
  const byId = new Map(g.nodes.map((n) => [n.id, n]));
  const chain = (id: string): string[] => {
    const up: string[] = [];
    for (let cur: string | undefined = id; cur; cur = byId.get(cur)?.parent) up.unshift(cur);
    return up;
  };
  const out: Weights = new Map();
  const into: Weights = new Map();
  for (const e of g.edges) {
    // an edge orders the two siblings at which the paths to its ends part
    const [a, b] = [chain(e.source), chain(e.target)];
    const i = a.findIndex((id, k) => id !== b[k]);
    if (i < 0 || !b[i]) continue;
    add(out, a[i], b[i], e.frequency);
    add(into, b[i], a[i], e.frequency);
  }

  const children = new Map<string | undefined, string[]>();
  for (const n of g.nodes) children.set(n.parent, [...(children.get(n.parent) ?? []), n.id]);
  const visit = (parent: string | undefined): VisNode[] =>
    orderSiblings(children.get(parent) ?? [], out, into).flatMap((id) => [byId.get(id)!, ...visit(id)]);
  return visit(undefined);
}
