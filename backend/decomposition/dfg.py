"""Method step 1: event log -> (optionally filtered) Directly-Follows Graph
in the internal ``ProcessGraph`` format.

Sources:
* Goal of the edge filter: a filtered DFG in which every activity stays on a path
  from start to end, keeping the most frequent relations
  -> Chapela-Campa, Dumas, Mucientes & Lama (2022).
* ADDED by us: how it is reached (relative cut-off plus two strongest-edge trees,
  see ``filter_edges``).
"""

from __future__ import annotations

import heapq
from collections import defaultdict

import pandas as pd
import pm4py

from app.schemas import END_NODE_ID, START_NODE_ID, Edge, Node
from importers.base import ACTIVITY_COL, CASE_COL, TIMESTAMP_COL

DfgDict = dict[tuple[str, str], int]
RawEdge = tuple[str, str, int]  # (source id, target id, frequency)


def activity_node_id(label: str) -> str:
    """Stable node id for an activity label."""
    return f"act::{label}"


def edge_id(source: str, target: str) -> str:
    return f"{source}->{target}"


def filter_activities(log: pd.DataFrame, threshold: float) -> pd.DataFrame:
    """Keep only events whose activity occurs at least ``threshold`` x (count of
    the most frequent activity). The remaining events are re-linked, i.e. this
    is a log projection, so the DFG stays consistent with the traces."""
    if threshold <= 0:
        return log
    counts = log[ACTIVITY_COL].value_counts()
    keep = counts[counts >= threshold * counts.max()].index
    return log[log[ACTIVITY_COL].isin(keep)]


def _strongest_tree(edges: list[RawEdge], root: str) -> set[tuple[str, str]]:
    """Edges of a tree that reaches every node reachable from ``root``.

    Always follows the most frequent edge that leaves the part reached so far,
    so the least frequent edge on the path to each node is as frequent as
    possible (a maximum-capacity path).
    """
    outgoing: dict[str, list[tuple[int, str, str]]] = defaultdict(list)
    for s, t, f in edges:
        outgoing[s].append((-f, s, t))
    tree: set[tuple[str, str]] = set()
    reached = {root}
    frontier = list(outgoing[root])
    heapq.heapify(frontier)
    while frontier:
        _, s, t = heapq.heappop(frontier)
        if t in reached:
            continue
        reached.add(t)
        tree.add((s, t))
        for edge in outgoing[t]:
            heapq.heappush(frontier, edge)
    return tree


def filter_edges(edges: list[RawEdge], threshold: float) -> list[RawEdge]:
    """Keep edges with frequency >= ``threshold`` x (max edge frequency), plus the
    rarer ones needed to keep every activity on a path from start to end.

    The cut-off alone leaves activities whose edges are all rare without any
    edge, so they float next to the process map.
    """
    if threshold <= 0 or not edges:
        return edges
    cutoff = threshold * max(f for _, _, f in edges)
    from_start = _strongest_tree(edges, START_NODE_ID)
    to_end = {(s, t) for t, s in _strongest_tree([(t, s, f) for s, t, f in edges], END_NODE_ID)}
    backbone = from_start | to_end
    return [e for e in edges if e[2] >= cutoff or (e[0], e[1]) in backbone]


def discover_dfg(log: pd.DataFrame) -> tuple[DfgDict, dict[str, int], dict[str, int]]:
    """Directly-follows relation + start/end activity counts (pm4py)."""
    dfg, start, end = pm4py.discover_dfg(
        log, case_id_key=CASE_COL, activity_key=ACTIVITY_COL, timestamp_key=TIMESTAMP_COL
    )
    return dict(dfg), dict(start), dict(end)


def build_flat_dfg(
    log: pd.DataFrame,
    activity_threshold: float = 0.0,
    edge_threshold: float = 0.0,
) -> tuple[list[Node], list[Edge], pd.DataFrame]:
    """Build the flat DFG (nodes + edges) of a normalised log.

    Returns the nodes, the edges, and the (activity-filtered) log that was used,
    so later steps (clustering, log projection) work on the same data.

    Edges (including start/end edges) are filtered by ``filter_edges``.
    """
    log = filter_activities(log, activity_threshold)
    dfg, starts, ends = discover_dfg(log)
    num_cases = int(log[CASE_COL].nunique())

    all_edges: list[RawEdge] = (
        [(activity_node_id(a), activity_node_id(b), f) for (a, b), f in dfg.items()]
        + [(START_NODE_ID, activity_node_id(a), f) for a, f in starts.items()]
        + [(activity_node_id(a), END_NODE_ID, f) for a, f in ends.items()]
    )
    all_edges = filter_edges(all_edges, edge_threshold)

    counts = log[ACTIVITY_COL].value_counts()
    nodes = [
        Node(id=START_NODE_ID, label="Start", type="start", frequency=num_cases),
        *(
            Node(id=activity_node_id(a), label=a, type="activity", frequency=int(c))
            for a, c in counts.items()
        ),
        Node(id=END_NODE_ID, label="End", type="end", frequency=num_cases),
    ]
    edges = [Edge(id=edge_id(s, t), source=s, target=t, frequency=int(f)) for s, t, f in all_edges]
    edges.sort(key=lambda e: -e.frequency)
    return nodes, edges, log
