"""Method step 6: metrics for the before/after comparison.

* Leaf-level DFG (identical before/after): nodes, edges, density.
* Readability of the decomposition: top-level view size, the largest view
  (max nodes / edges a user sees at once), hierarchy depth.
* Cluster quality: modularity of the top-level partition on the undirected
  DF graph, and the DF edges that cross a subprocess boundary (count, share
  of edges, share of transitions).
* Navigation cost: average number of clicks (subprocess expansions) needed
  to reach an activity.

Sources: evaluating both the abstract model and the sub-models
-> Sun & Bauer (2016); modularity -> Newman & Girvan (2004).
ADDED by us: "max nodes / edges per view" as a readability measure for the
interactive zoom-in/zoom-out setting; the frequency-weighted crossing share;
average clicks to reach an activity.
"""

from __future__ import annotations

from collections import defaultdict

import networkx as nx
from networkx.algorithms.community import modularity as nx_modularity

from app.schemas import ROOT_VIEW_ID, Edge, GraphMetrics, Node, View


def _depth(node_id: str, parent_of: dict[str, str | None]) -> int:
    d, cur = 0, parent_of.get(node_id)
    while cur is not None:
        d, cur = d + 1, parent_of.get(cur)
    return d


def _top_ancestor(node_id: str, parent_of: dict[str, str | None]) -> str:
    cur = node_id
    while parent_of.get(cur) is not None:
        cur = parent_of[cur]  # type: ignore[assignment]
    return cur


def top_level_modularity(nodes: list[Node], edges: list[Edge]) -> float | None:
    """Modularity of the top-level clusters on the undirected, frequency-weighted
    activity DF graph (start/end and self-loops excluded)."""
    activities = {n.id for n in nodes if n.type == "activity"}
    parent_of = {n.id: n.parent for n in nodes}
    g = nx.Graph()
    g.add_nodes_from(activities)
    sym: dict[tuple[str, str], int] = defaultdict(int)
    for e in edges:
        if e.kind == "flow" and e.source in activities and e.target in activities and e.source != e.target:
            sym[tuple(sorted((e.source, e.target)))] += e.frequency  # type: ignore[index]
    for (a, b), f in sym.items():
        g.add_edge(a, b, weight=f)
    if g.number_of_edges() == 0:
        return None
    groups: dict[str, set[str]] = defaultdict(set)
    for a in activities:
        groups[_top_ancestor(a, parent_of)].add(a)
    return round(nx_modularity(g, list(groups.values()), weight="weight"), 4)


def crossing_stats(nodes: list[Node], edges: list[Edge]) -> tuple[int, float | None, float | None]:
    """(crossing edges, their share of activity-to-activity DF edges, their
    share of the DF frequency). An edge crosses when its two activities have
    different parents (any subprocess boundary)."""
    parent_of = {n.id: n.parent for n in nodes}
    activity_ids = {n.id for n in nodes if n.type == "activity"}
    inner = [e for e in edges if e.kind == "flow" and e.source in activity_ids and e.target in activity_ids]
    crossing = [e for e in inner if parent_of[e.source] != parent_of[e.target]]
    total_freq = sum(e.frequency for e in inner)
    share = round(len(crossing) / len(inner), 4) if inner else None
    freq_share = round(sum(e.frequency for e in crossing) / total_freq, 4) if total_freq else None
    return len(crossing), share, freq_share


def avg_clicks_to_activity(nodes: list[Node]) -> float:
    """Mean number of subprocess ancestors of an activity, i.e. expand clicks
    needed in the expand/collapse view before the activity is visible."""
    parent_of = {n.id: n.parent for n in nodes}
    depths = [_depth(n.id, parent_of) for n in nodes if n.type == "activity"]
    return round(sum(depths) / len(depths), 3) if depths else 0.0


def compute_graph_metrics(
    nodes: list[Node], edges: list[Edge], views: dict[str, View] | None = None
) -> GraphMetrics:
    """Compute all metrics of a ProcessGraph (flat or decomposed)."""
    flow_edges = [e for e in edges if e.kind == "flow"]
    leaves = [n for n in nodes if n.type != "subprocess"]
    subprocesses = [n for n in nodes if n.type == "subprocess"]
    parent_of = {n.id: n.parent for n in nodes}
    activity_ids = {n.id for n in leaves if n.type == "activity"}

    g = nx.DiGraph()
    g.add_nodes_from(n.id for n in leaves)
    g.add_edges_from((e.source, e.target) for e in flow_edges)

    views = views or {}
    root = views.get(ROOT_VIEW_ID)
    decomposed = bool(subprocesses)
    crossing = crossing_stats(nodes, edges)

    return GraphMetrics(
        num_nodes=len(leaves),
        num_edges=len(flow_edges),
        num_activities=len(activity_ids),
        density=round(nx.density(g), 4) if len(leaves) > 1 else 0.0,
        num_subprocesses=len(subprocesses),
        hierarchy_depth=max((_depth(n.id, parent_of) for n in nodes), default=0),
        top_level_nodes=root.metrics.num_nodes if root else None,
        top_level_edges=root.metrics.num_edges if root else None,
        max_nodes_per_view=max((v.metrics.num_nodes for v in views.values()), default=None),
        max_edges_per_view=max((v.metrics.num_edges for v in views.values()), default=None),
        modularity=top_level_modularity(nodes, edges) if decomposed else None,
        crossing_edges=crossing[0] if decomposed else None,
        crossing_share=crossing[1] if decomposed else None,
        crossing_frequency_share=crossing[2] if decomposed else None,
        avg_clicks_to_activity=avg_clicks_to_activity(nodes),
    )
