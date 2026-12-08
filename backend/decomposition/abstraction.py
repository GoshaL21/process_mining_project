"""Method step 4: abstraction of the activity tree into the ``ProcessGraph``.

* Every inner tree node becomes a ``subprocess`` node (supernode); activities
  get ``parent`` = their enclosing subprocess. Start/end stay at top level.
* For every view (the root and each subprocess) we build a small DFG over its
  *direct children*:
    1. log projection: keep only the events of activities below the view,
    2. relabel each event with the direct child of the view it belongs to,
    3. merge consecutive events of the same child *subprocess* into one
       (one visit of a subprocess = one node occurrence),
    4. count directly-follows pairs and start/end occurrences.
  For the root view step 1 is a no-op, so edges between supernodes are the
  summed leaf frequencies (only self-loops differ).

Sources:
* Log projection to build each subprocess's DFG, activity tree as hierarchy
  -> FlexHMiner, Lu, Gal & Reijers (2020).
* Collapsing clusters into supernodes with aggregated edges and evaluating
  the high-level model and the sub-models separately -> Sun & Bauer (2016).
* ADDED by us: merging consecutive visits of the same subprocess (step 3),
  and keeping explicit start/end nodes in every inner view.
"""

from __future__ import annotations

from collections import Counter

import pandas as pd

from app.schemas import END_NODE_ID, ROOT_VIEW_ID, START_NODE_ID, Edge, Hierarchy, Node, View, ViewMetrics
from decomposition.clustering import TreeNode
from decomposition.dfg import activity_node_id, edge_id
from importers.base import ACTIVITY_COL, CASE_COL
from app.llm.naming import fallback_name

ViewDfg = tuple[Counter[tuple[str, str]], Counter[str], Counter[str]]


def tree_to_nodes(
    tree: TreeNode, activity_counts: dict[str, int], num_cases: int
) -> tuple[list[Node], Hierarchy]:
    """Nodes (start, subprocesses, activities, end) with parent/depth set, plus
    the hierarchy index. ``tree`` itself is the invisible root."""
    nodes: list[Node] = [Node(id=START_NODE_ID, label="Start", type="start", frequency=num_cases)]
    hierarchy = Hierarchy()
    sp_index = 0

    def child_id(c: TreeNode | str) -> str:
        return c.id if isinstance(c, TreeNode) else activity_node_id(c)

    def visit(t: TreeNode, parent: str | None, depth: int) -> None:
        nonlocal sp_index
        for c in t.children:
            if isinstance(c, TreeNode):
                sp_index += 1
                acts = c.activities()
                nodes.append(
                    Node(
                        id=c.id,
                        label=fallback_name(acts, activity_counts, sp_index),
                        type="subprocess",
                        parent=parent,
                        frequency=sum(activity_counts.get(a, 0) for a in acts),
                        depth=depth,
                        meta={
                            "num_activities": len(acts),
                            "activities": sorted(acts, key=lambda a: (-activity_counts.get(a, 0), a)),
                            "naming": "fallback",
                        },
                    )
                )
                hierarchy.children[c.id] = [child_id(x) for x in c.children]
                if parent is None:
                    hierarchy.roots.append(c.id)
                visit(c, c.id, depth + 1)
            else:
                nodes.append(
                    Node(
                        id=activity_node_id(c),
                        label=c,
                        type="activity",
                        parent=parent,
                        frequency=activity_counts.get(c, 0),
                        depth=depth,
                    )
                )

    visit(tree, None, 0)
    nodes.append(Node(id=END_NODE_ID, label="End", type="end", frequency=num_cases))
    return nodes, hierarchy


def view_dfg(log: pd.DataFrame, child_of: dict[str, str], merge_ids: set[str]) -> ViewDfg:
    """DFG of one view.

    ``child_of`` maps each activity below the view to the id of the view's
    direct child containing it; consecutive events mapped to an id in
    ``merge_ids`` (child subprocesses) are merged. ``log`` must be sorted by
    case and timestamp (guaranteed by the importers).
    """
    projected = log.loc[log[ACTIVITY_COL].isin(child_of.keys()), [CASE_COL, ACTIVITY_COL]]
    seq = pd.DataFrame(
        {"case": projected[CASE_COL].to_numpy(), "label": projected[ACTIVITY_COL].map(child_of).to_numpy()}
    )
    same_case_as_prev = seq["case"].eq(seq["case"].shift())
    repeated_visit = same_case_as_prev & seq["label"].eq(seq["label"].shift()) & seq["label"].isin(merge_ids)
    seq = seq[~repeated_visit].reset_index(drop=True)

    first = ~seq["case"].eq(seq["case"].shift())
    last = ~seq["case"].eq(seq["case"].shift(-1))
    nxt = seq["label"].shift(-1)

    starts: Counter[str] = Counter(seq.loc[first, "label"].value_counts().to_dict())
    ends: Counter[str] = Counter(seq.loc[last, "label"].value_counts().to_dict())
    pair_counts = pd.DataFrame({"a": seq.loc[~last, "label"], "b": nxt[~last]}).value_counts()
    edges: Counter[tuple[str, str]] = Counter({(a, b): int(f) for (a, b), f in pair_counts.items()})
    return edges, starts, ends


def _view_edges(view_id: str, dfg: ViewDfg, edge_threshold: float) -> list[Edge]:
    pairs, starts, ends = dfg
    raw = (
        list(pairs.items())
        + [((START_NODE_ID, a), f) for a, f in starts.items()]
        + [((a, END_NODE_ID), f) for a, f in ends.items()]
    )
    if edge_threshold > 0 and raw:
        cutoff = edge_threshold * max(f for _, f in raw)
        raw = [r for r in raw if r[1] >= cutoff]
    edges = [
        Edge(id=f"{view_id}::{edge_id(s, t)}", source=s, target=t, frequency=int(f), kind="aggregated")
        for (s, t), f in raw
    ]
    return sorted(edges, key=lambda e: -e.frequency)


def view_metrics(num_children: int, edges: list[Edge]) -> ViewMetrics:
    """Size of a view without the artificial start/end nodes."""
    inner = [e for e in edges if e.source != START_NODE_ID and e.target != END_NODE_ID]
    possible = num_children * (num_children - 1) + num_children  # incl. self-loops
    return ViewMetrics(
        num_nodes=num_children,
        num_edges=len(inner),
        density=round(len(inner) / possible, 4) if possible else 0.0,
    )


def build_views(
    tree: TreeNode, log: pd.DataFrame, labels: dict[str, str], edge_threshold: float = 0.0
) -> dict[str, View]:
    """One ``View`` per tree node (root + every subprocess)."""
    views: dict[str, View] = {}
    for t in tree.subtrees():
        child_of: dict[str, str] = {}
        merge_ids: set[str] = set()
        child_ids: list[str] = []
        for c in t.children:
            if isinstance(c, TreeNode):
                merge_ids.add(c.id)
                child_ids.append(c.id)
                child_of.update({a: c.id for a in c.activities()})
            else:
                cid = activity_node_id(c)
                child_ids.append(cid)
                child_of[c] = cid
        edges = _view_edges(t.id, view_dfg(log, child_of, merge_ids), edge_threshold)
        vid = ROOT_VIEW_ID if t.id == "root" else t.id
        views[vid] = View(
            id=vid,
            label="Top level" if vid == ROOT_VIEW_ID else labels.get(t.id, t.id),
            node_ids=[START_NODE_ID, *child_ids, END_NODE_ID],
            edges=edges,
            metrics=view_metrics(len(child_ids), edges),
        )
    return views
