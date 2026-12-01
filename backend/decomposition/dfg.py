"""Method step 1: event log -> (optionally filtered) Directly-Follows Graph
in the internal ``ProcessGraph`` format."""

from __future__ import annotations

import pandas as pd
import pm4py

from app.schemas import END_NODE_ID, START_NODE_ID, Edge, Node
from importers.base import ACTIVITY_COL, CASE_COL, TIMESTAMP_COL

DfgDict = dict[tuple[str, str], int]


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

    Edge filtering keeps every edge with frequency >= ``edge_threshold`` x
    (max edge frequency); start/end edges are filtered the same way.
    """
    log = filter_activities(log, activity_threshold)
    dfg, starts, ends = discover_dfg(log)
    num_cases = int(log[CASE_COL].nunique())

    all_edges: list[tuple[str, str, int]] = (
        [(activity_node_id(a), activity_node_id(b), f) for (a, b), f in dfg.items()]
        + [(START_NODE_ID, activity_node_id(a), f) for a, f in starts.items()]
        + [(activity_node_id(a), END_NODE_ID, f) for a, f in ends.items()]
    )
    if edge_threshold > 0 and all_edges:
        cutoff = edge_threshold * max(f for _, _, f in all_edges)
        all_edges = [e for e in all_edges if e[2] >= cutoff]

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
