from __future__ import annotations

import pytest

from app.schemas import END_NODE_ID, START_NODE_ID
from decomposition.dfg import activity_node_id, build_flat_dfg
from importers import load_file
from metrics import compute_graph_metrics
from tests.conftest import REPAIR_CSV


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
    _, edges, _ = build_flat_dfg(repair_log, edge_threshold=0.2)
    assert all(e.frequency >= 0.2 * 1104 for e in edges)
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
