"""Method step 5: name the subprocesses of a finished decomposition.

Runs *after* clustering and abstraction and only rewrites ``Node.label`` /
``View.label`` and ``Node.meta`` of subprocess nodes. Parents, edges and
metrics are untouched, so LLM naming can never change the decomposition.
"""

from __future__ import annotations

from app.llm import ClusterInfo, ClusterName, NamingService
from app.schemas import END_NODE_ID, START_NODE_ID, Node, View

TOP_TRANSITIONS = 5


def build_cluster_infos(nodes: list[Node], views: dict[str, View]) -> list[ClusterInfo]:
    """Context for every subprocess, in pre-order (parents before children)."""
    by_id = {n.id: n for n in nodes}
    subprocesses = [n for n in nodes if n.type == "subprocess"]
    infos: list[ClusterInfo] = []
    for sp in subprocesses:
        view = views.get(sp.id)
        transitions: list[tuple[str, str, int]] = []
        if view is not None:
            inner = [e for e in view.edges if e.source not in (START_NODE_ID, END_NODE_ID) and e.target not in (START_NODE_ID, END_NODE_ID)]
            for e in sorted(inner, key=lambda e: -e.frequency)[:TOP_TRANSITIONS]:
                transitions.append((by_id[e.source].label, by_id[e.target].label, e.frequency))
        parent = by_id[sp.parent].label if sp.parent else "top level"
        siblings = [n.label for n in subprocesses if n.parent == sp.parent and n.id != sp.id]
        infos.append(
            ClusterInfo(
                id=sp.id,
                activities=list(sp.meta.get("activities", [])),
                transitions=transitions,
                parent=parent,
                siblings=siblings,
                fallback=sp.label,
            )
        )
    return infos


def apply_names(nodes: list[Node], views: dict[str, View], names: dict[str, ClusterName]) -> None:
    """Write the chosen names into subprocess nodes and their views."""
    for n in nodes:
        result = names.get(n.id)
        if n.type != "subprocess" or result is None:
            continue
        n.meta["fallback_name"] = n.label
        if result.source == "fallback":
            n.meta["naming"] = "fallback"
            continue
        n.label = result.name
        n.meta.update(
            naming="llm",
            llm_model=result.model,
            llm_cached=result.source == "cache",
            short_description=result.short_description or "",
        )
        if n.id in views:
            views[n.id].label = result.name


def name_subprocesses(
    nodes: list[Node], views: dict[str, View], namer: NamingService, process_context: str
) -> list[str]:
    """Name all subprocesses; returns warnings. Never raises."""
    infos = build_cluster_infos(nodes, views)
    if not infos:
        return []
    try:
        names, warnings = namer.name_clusters(infos, process_context)
    except Exception as exc:  # noqa: BLE001 - defence in depth; the service itself never raises
        return [f"LLM naming skipped ({type(exc).__name__}); fallback names used."]
    apply_names(nodes, views, names)
    n_llm = sum(1 for r in names.values() if r.source != "fallback")
    n_cached = sum(1 for r in names.values() if r.source == "cache")
    if n_llm:
        warnings.insert(
            0, f"LLM names ({namer.model}): {n_llm}/{len(infos)} subprocesses, {n_cached} from cache."
        )
    return warnings
