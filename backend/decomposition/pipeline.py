"""Entry point: imported dataset + parameters -> ``ProcessGraph``.

    log --(1) filter + DFG--> flat DFG
        --(2) similarity graph--> weighted activity graph
        --(3) recursive Leiden/Louvain--> activity tree
        --(4) abstraction + log projection--> nodes with parents + per-view DFGs
        --(6) metrics
        --(5) optional LLM naming of subprocesses (labels only)
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager

from app.llm import NamingService
from app.schemas import DecomposeParams, Edge, ProcessGraph
from decomposition.abstraction import build_views, tree_to_nodes
from decomposition.clustering import ClusteringConfig, ScoreWeights, TreeNode, build_activity_tree
from decomposition.dfg import activity_node_id, build_flat_dfg, discover_dfg
from decomposition.naming_step import name_subprocesses
from decomposition.weights import build_similarity_graph
from importers.base import ACTIVITY_COL, CASE_COL, ImportResult, summarize_log
from metrics import compute_graph_metrics


@contextmanager
def _stage(timings: dict[str, float] | None, name: str) -> Iterator[None]:
    """Add the wall-clock seconds of the block to ``timings[name]`` (if given)."""
    start = time.perf_counter()
    try:
        yield
    finally:
        if timings is not None:
            timings[name] = timings.get(name, 0.0) + time.perf_counter() - start


def _edges_below_cutoff(edges: list[Edge], threshold: float) -> int:
    """Number of edges that ``filter_edges`` kept only for connectivity."""
    cutoff = threshold * max((e.frequency for e in edges), default=0)
    return sum(e.frequency < cutoff for e in edges)


def run_pipeline(
    data: ImportResult,
    params: DecomposeParams,
    namer: NamingService | None = None,
    timings: dict[str, float] | None = None,
) -> ProcessGraph:
    """Run the decomposition pipeline for one dataset.

    ``namer`` is used only if ``params.llm_naming`` is set; it renames
    subprocesses after the decomposition is final. If ``timings`` is given it
    receives the seconds spent per stage: dfg, clustering, abstraction,
    naming, metrics (used by the experiments).
    """
    if data.log is None:
        # Model-only import (e.g. BPMN): the importer already produced the graph.
        if data.graph is None:
            raise ValueError("Dataset has neither a log nor a graph.")
        return data.graph

    warnings: list[str] = []
    with _stage(timings, "dfg"):
        flat_nodes, flow_edges, log = build_flat_dfg(
            data.log,
            activity_threshold=params.activity_threshold,
            edge_threshold=params.edge_threshold,
        )
        activities = sorted(log[ACTIVITY_COL].unique())
        counts = {str(a): int(c) for a, c in log[ACTIVITY_COL].value_counts().items()}
        num_cases = int(log[CASE_COL].nunique())
        rare = _edges_below_cutoff(flow_edges, params.edge_threshold)
        if rare:
            warnings.append(
                f"Edge filter: {rare} edge{'s' if rare > 1 else ''} below the cut-off "
                f"{'were' if rare > 1 else 'was'} kept so that every activity stays connected to start and end."
            )

    if params.mode == "flat":
        tree = TreeNode(id="root", children=list(activities))
    else:
        with _stage(timings, "clustering"):
            # Clustering uses the DF relation *after* edge filtering, so noise
            # removed by the user does not influence the clusters.
            dfg, _, _ = discover_dfg(log)
            kept = {(e.source, e.target) for e in flow_edges}
            dfg = {(a, b): f for (a, b), f in dfg.items() if (activity_node_id(a), activity_node_id(b)) in kept}
            sim = build_similarity_graph(log, dfg, params.weights)
            cfg = ClusteringConfig(
                max_cluster_size=params.max_cluster_size,
                max_depth=params.max_depth,
                algorithm=params.algorithm,
                resolution=params.resolution,
                seed=params.random_seed,
                score=ScoreWeights(**params.selection.model_dump()),
            )
            tree = build_activity_tree(sim, cfg, warnings)
            if all(isinstance(c, str) for c in tree.children):
                warnings.append(
                    f"No subprocesses created: {len(activities)} activities already fit in one view "
                    f"(max_cluster_size={params.max_cluster_size})."
                )

    with _stage(timings, "abstraction"):
        if params.mode == "flat":
            nodes = flat_nodes
            hierarchy = None
        else:
            nodes, hierarchy = tree_to_nodes(tree, counts, num_cases)
        labels = {n.id: n.label for n in nodes}
        views = build_views(tree, log, labels, edge_threshold=params.edge_threshold)

    with _stage(timings, "naming"):
        if params.mode == "decomposed" and params.llm_naming:
            if namer is None:
                warnings.append("LLM naming requested but no naming service is configured; fallback names used.")
            else:
                context = f"{num_cases} cases, {len(activities)} activities"
                warnings.extend(name_subprocesses(nodes, views, namer, context))

    with _stage(timings, "metrics"):
        metrics = compute_graph_metrics(nodes, flow_edges, views)
        summary = summarize_log(log)

    graph = ProcessGraph(
        dataset_id=params.dataset_id,
        view=params.mode,
        nodes=nodes,
        edges=flow_edges,
        views=views,
        metrics=metrics,
        log_summary=summary,
        params=params,
        warnings=warnings,
    )
    if hierarchy is not None:
        graph.hierarchy = hierarchy
    return graph
