from __future__ import annotations

import pytest

from app.schemas import END_NODE_ID, START_NODE_ID, DecomposeParams
from decomposition import run_pipeline
from decomposition.dfg import activity_node_id, build_flat_dfg, filter_edges
from importers import load_file
from metrics import compute_graph_metrics
from tests.conftest import REPAIR_CSV, SAMPLES


@pytest.fixture(scope="module")
def repair_log():
    return load_file(REPAIR_CSV, REPAIR_CSV.name).log


def test_flat_dfg_repair(repair_log) -> None:
    nodes, edges, _ = build_flat_dfg(repair_log)
    assert len(nodes) == 10  # 8 activities + start + end
    assert len(edges) == 25
    by_pair = {(e.source, e.target): e.frequency for e in edges}
    assert by_pair[(START_NODE_ID, activity_node_id("Register"))] == 1104
    assert by_pair[(activity_node_id("Register"), activity_node_id("Analyze Defect"))] == 1104
    assert by_pair[(activity_node_id("Archive Repair"), END_NODE_ID)] == 1000
    # every case starts and ends once
    assert sum(f for (s, _), f in by_pair.items() if s == START_NODE_ID) == 1104
    assert sum(f for (_, t), f in by_pair.items() if t == END_NODE_ID) == 1104
    assert all(n.parent is None for n in nodes)


def test_edge_and_activity_filters(repair_log) -> None:
    _, all_edges, _ = build_flat_dfg(repair_log)
    _, edges, _ = build_flat_dfg(repair_log, edge_threshold=0.1)
    # at this cut-off nothing gets disconnected, so it is a plain threshold
    assert [e.id for e in edges] == [e.id for e in all_edges if e.frequency >= 0.1 * 1104]
    nodes, _, used = build_flat_dfg(repair_log, activity_threshold=0.5)
    labels = {n.label for n in nodes if n.type == "activity"}
    assert "Restart Repair" not in labels  # 406 events < 0.5 * 1104
    assert set(used["concept:name"].unique()) == labels


def test_flat_metrics(repair_log) -> None:
    nodes, edges, _ = build_flat_dfg(repair_log)
    m = compute_graph_metrics(nodes, edges)
    assert (m.num_nodes, m.num_edges, m.num_activities) == (10, 25, 8)
    assert m.density == round(25 / (10 * 9), 4)
    assert m.num_subprocesses == 0 and m.crossing_edges is None
    assert m.crossing_share is None and m.crossing_frequency_share is None
    assert m.avg_clicks_to_activity == 0.0  # flat: every activity is visible
    assert m.max_nodes_per_view is None  # no views passed


# --------------------------------------------------------------------------- #
# The edge filter never disconnects an activity
# --------------------------------------------------------------------------- #
def off_path(node_ids: list[str], pairs: list[tuple[str, str]]) -> set[str]:
    """Nodes that are not on any path from start to end."""

    def reach(root: str, links: list[tuple[str, str]]) -> set[str]:
        seen, todo = {root}, [root]
        while todo:
            cur = todo.pop()
            for s, t in links:
                if s == cur and t not in seen:
                    seen.add(t)
                    todo.append(t)
        return seen

    connected = reach(START_NODE_ID, pairs) & reach(END_NODE_ID, [(t, s) for s, t in pairs])
    return set(node_ids) - connected


@pytest.mark.parametrize("threshold", [0.05, 0.3, 0.5, 1.0])
@pytest.mark.parametrize("sample", ["repairExample.csv", "running-example.xes"])
def test_edge_filter_keeps_every_node_connected(sample: str, threshold: float) -> None:
    data = load_file(SAMPLES / sample, sample)
    g = run_pipeline(data, DecomposeParams(dataset_id="x", edge_threshold=threshold))
    leaves = [n.id for n in g.nodes if n.type != "subprocess"]
    assert off_path(leaves, [(e.source, e.target) for e in g.edges]) == set()
    for view in g.views.values():
        assert off_path(view.node_ids, [(e.source, e.target) for e in view.edges]) == set(), view.id


def test_edge_filter_prefers_the_most_frequent_connection() -> None:
    s, e = START_NODE_ID, END_NODE_ID
    edges = [(s, "a", 100), ("a", "b", 100), ("b", e, 100), ("a", "rare", 3), ("b", "rare", 1), ("rare", e, 1), ("rare", "b", 3)]
    # "rare" is entered from a and left to b, its strongest edges; the weaker ones are dropped
    assert set(filter_edges(edges, 0.5)) == {(s, "a", 100), ("a", "b", 100), ("b", e, 100), ("a", "rare", 3), ("rare", "b", 3)}
    assert filter_edges(edges, 0.0) == edges


def test_kept_rare_edges_are_reported() -> None:
    data = load_file(REPAIR_CSV, REPAIR_CSV.name)
    notes = run_pipeline(data, DecomposeParams(dataset_id="x", edge_threshold=0.5)).warnings
    assert any(n.startswith("Edge filter:") for n in notes)
    assert not any(n.startswith("Edge filter:") for n in run_pipeline(data, DecomposeParams(dataset_id="x")).warnings)
