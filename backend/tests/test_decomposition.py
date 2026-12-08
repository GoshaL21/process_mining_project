"""Tests of method steps 2-4 and 6 on repairExample."""

from __future__ import annotations

from collections import Counter

import pytest

from app.schemas import END_NODE_ID, ROOT_VIEW_ID, START_NODE_ID, DecomposeParams, EdgeWeights
from decomposition import run_pipeline
from decomposition.abstraction import view_dfg
from decomposition.clustering import ClusteringConfig, TreeNode, build_activity_tree
from decomposition.dfg import activity_node_id, discover_dfg
from decomposition.weights import (
    build_similarity_graph,
    cooccurrence_similarity,
    directly_follows_similarity,
    name_similarity,
    pair,
)
from importers import load_file
from tests.conftest import REPAIR_CSV

DF_ONLY = EdgeWeights(directly_follows=1, co_occurrence=0)


@pytest.fixture(scope="module")
def data():
    return load_file(REPAIR_CSV, REPAIR_CSV.name)


@pytest.fixture(scope="module")
def log(data):
    return data.log


# ---- step 2: weights ------------------------------------------------------- #
def test_directly_follows_similarity_is_symmetric_and_normalised(log) -> None:
    dfg, _, _ = discover_dfg(log)
    sim = directly_follows_similarity(dfg)
    assert max(sim.values()) == 1.0
    assert sim[pair("Register", "Analyze Defect")] == 1.0  # 1104 = strongest pair
    # Test Repair <-> Archive Repair: 785 one way, 0 back
    assert sim[pair("Test Repair", "Archive Repair")] == pytest.approx(785 / 1104)


def test_cooccurrence_is_jaccard(log) -> None:
    sim = cooccurrence_similarity(log)
    assert sim[pair("Register", "Analyze Defect")] == 1.0  # both in every case
    assert all(0 < v <= 1 for v in sim.values())


def test_name_similarity_tokens() -> None:
    sim = name_similarity(["Repair (Simple)", "Repair (Complex)", "Register"])
    assert sim == {pair("Repair (Simple)", "Repair (Complex)"): pytest.approx(1 / 3)}


def test_combined_weights_equal_single_component(log) -> None:
    dfg, _, _ = discover_dfg(log)
    sg = build_similarity_graph(log, dfg, DF_ONLY)
    assert sg.weights == directly_follows_similarity(dfg)
    assert len(sg.activities) == 8


# ---- step 3: clustering ---------------------------------------------------- #
def _tree(log, **cfg):
    dfg, _, _ = discover_dfg(log)
    sg = build_similarity_graph(log, dfg, cfg.pop("weights", EdgeWeights()))
    warnings: list[str] = []
    return build_activity_tree(sg, ClusteringConfig(**cfg), warnings), warnings


@pytest.mark.parametrize("algorithm", ["leiden", "louvain"])
@pytest.mark.parametrize("max_size", [2, 3, 5, 7])
def test_tree_is_a_partition_of_activities(log, algorithm, max_size) -> None:
    tree, _ = _tree(log, max_cluster_size=max_size, algorithm=algorithm)
    acts = tree.activities()
    assert sorted(acts) == sorted(log["concept:name"].unique())
    assert len(acts) == len(set(acts))


def test_tree_respects_size_limit_or_warns(log) -> None:
    tree, warnings = _tree(log, max_cluster_size=3, max_depth=5)
    for t in tree.subtrees():
        limit = 3 if t.id == "root" else 3 + 2  # subprocesses may keep N + split_slack
        if len(t.children) > limit:
            assert any(t.id in w for w in warnings)


def test_depth_limit(log) -> None:
    tree, warnings = _tree(log, max_cluster_size=2, max_depth=1)
    for child in tree.children:
        if not isinstance(child, str):
            assert all(isinstance(c, str) for c in child.children)


def test_clustering_is_deterministic(log) -> None:
    a, _ = _tree(log, seed=7)
    b, _ = _tree(log, seed=7)
    assert [t.activities() for t in a.subtrees()] == [t.activities() for t in b.subtrees()]


def test_no_split_when_graph_is_small(log) -> None:
    tree, _ = _tree(log, max_cluster_size=8)
    assert all(isinstance(c, str) for c in tree.children)


# ---- step 4: abstraction / views ------------------------------------------- #
def test_root_view_of_flat_tree_equals_pm4py_dfg(log) -> None:
    acts = list(log["concept:name"].unique())
    edges, starts, ends = view_dfg(log, {a: a for a in acts}, merge_ids=set())
    dfg, s, e = discover_dfg(log)
    assert dict(edges) == dfg and dict(starts) == s and dict(ends) == e


def test_merge_consecutive_subprocess_events(log) -> None:
    # Put everything into one subprocess: each case = exactly one visit.
    acts = list(log["concept:name"].unique())
    edges, starts, ends = view_dfg(log, {a: "sp" for a in acts}, merge_ids={"sp"})
    assert not edges
    assert starts == Counter({"sp": 1104}) and ends == Counter({"sp": 1104})


def test_decomposed_graph_structure(data) -> None:
    g = run_pipeline(data, DecomposeParams(dataset_id="t", weights=DF_ONLY))
    ids = {n.id for n in g.nodes}
    subs = {n.id for n in g.nodes if n.type == "subprocess"}
    assert subs and set(g.views) == subs | {ROOT_VIEW_ID}
    # parents exist, hierarchy index agrees with Node.parent
    for n in g.nodes:
        assert n.parent is None or n.parent in subs
    for sp, children in g.hierarchy.children.items():
        assert {n.id for n in g.nodes if n.parent == sp} == set(children)
    assert set(g.hierarchy.roots) == {n.id for n in g.nodes if n.type == "subprocess" and n.parent is None}
    # every view references only known nodes, and flow is conserved at the root
    for v in g.views.values():
        assert set(v.node_ids) <= ids
        for e in v.edges:
            assert e.source in v.node_ids and e.target in v.node_ids
    root = g.views[ROOT_VIEW_ID]
    out_start = sum(e.frequency for e in root.edges if e.source == START_NODE_ID)
    into_end = sum(e.frequency for e in root.edges if e.target == END_NODE_ID)
    assert out_start == into_end == 1104
    # flow edges (leaf DFG) are unchanged by decomposition
    flat = run_pipeline(data, DecomposeParams(dataset_id="t", mode="flat"))
    assert {e.id: e.frequency for e in g.edges} == {e.id: e.frequency for e in flat.edges}


def test_df_only_separates_register_phase(data) -> None:
    g = run_pipeline(data, DecomposeParams(dataset_id="t", weights=DF_ONLY))
    parent = {n.id: n.parent for n in g.nodes}
    assert parent[activity_node_id("Register")] == parent[activity_node_id("Analyze Defect")]
    assert parent[activity_node_id("Register")] != parent[activity_node_id("Test Repair")]


# ---- step 6: metrics ------------------------------------------------------- #
def test_metrics_before_after(data) -> None:
    flat = run_pipeline(data, DecomposeParams(dataset_id="t", mode="flat")).metrics
    dec = run_pipeline(data, DecomposeParams(dataset_id="t", weights=DF_ONLY)).metrics
    assert (flat.num_nodes, flat.num_edges) == (dec.num_nodes, dec.num_edges)
    assert flat.top_level_nodes == 8 and flat.modularity is None
    assert dec.top_level_nodes is not None and dec.top_level_nodes < flat.top_level_nodes
    assert dec.max_nodes_per_view is not None and dec.max_nodes_per_view <= 7
    assert dec.modularity is not None and dec.modularity > 0
    assert dec.crossing_edges is not None and dec.crossing_edges < dec.num_edges
    assert dec.hierarchy_depth >= 1 and dec.num_subprocesses >= 1
    assert 0 < dec.crossing_share < 1 and 0 < dec.crossing_frequency_share < 1
    assert 0 < dec.avg_clicks_to_activity <= dec.hierarchy_depth


def test_crossing_shares_and_clicks_on_a_hand_made_graph() -> None:
    from app.schemas import Edge, Node
    from metrics import compute_graph_metrics

    nodes = [
        Node(id="sp::1", label="P", type="subprocess"),
        Node(id="sp::1.1", label="Q", type="subprocess", parent="sp::1"),
        Node(id="act::a", label="a", type="activity", parent="sp::1.1"),
        Node(id="act::b", label="b", type="activity", parent="sp::1.1"),
        Node(id="act::c", label="c", type="activity", parent="sp::1"),
        Node(id="act::d", label="d", type="activity"),
        Node(id=START_NODE_ID, label="start", type="start"),
    ]
    edges = [
        Edge(id="1", source="act::a", target="act::b", frequency=90),  # inside Q
        Edge(id="2", source="act::b", target="act::c", frequency=6),  # Q -> P: crosses
        Edge(id="3", source="act::c", target="act::d", frequency=4),  # P -> top: crosses
        Edge(id="4", source=START_NODE_ID, target="act::a", frequency=100),  # start edges are ignored
    ]
    m = compute_graph_metrics(nodes, edges)
    assert m.crossing_edges == 2
    assert m.crossing_share == round(2 / 3, 4)
    assert m.crossing_frequency_share == round(10 / 100, 4)  # weighted: few transitions cross
    assert m.avg_clicks_to_activity == round((2 + 2 + 1 + 0) / 4, 3)


def test_resolution_search_bisects_instead_of_oscillating(monkeypatch) -> None:
    """Regression (found on Sepsis): k(resolution) jumps from 1 to 7 between two
    factor steps; a fixed-factor search oscillated forever. Bisection must find
    the narrow resolution band that gives 2..N clusters."""
    import decomposition.clustering as clustering
    from decomposition.weights import SimilarityGraph

    acts = [f"a{i}" for i in range(14)]

    def fake_detect(activities, sim, algorithm, resolution, seed):
        # the 2..N band [1.01, 1.05) lies between grid points, so the grid finds
        # nothing valid and the bisection fallback must find the band
        k = 1 if resolution < 1.01 else (3 if resolution < 1.05 else 7)
        return [activities[i::k] for i in range(k)]

    monkeypatch.setattr(clustering, "detect_communities", fake_detect)
    cfg = ClusteringConfig(max_cluster_size=5, resolution=0.5)
    parts = clustering.split_cluster(acts, SimilarityGraph(activities=acts, weights={}), cfg)
    assert len(parts) == 3


# --------------------------------------------------------------------------- #
# Resolution selection: grid + combined score (fix 3)
# --------------------------------------------------------------------------- #
def _two_triangles():
    from decomposition.weights import SimilarityGraph, pair

    acts = ["a", "b", "c", "x", "y", "z"]
    df = {pair("a", "b"): 10, pair("b", "c"): 10, pair("a", "c"): 10,
          pair("x", "y"): 10, pair("y", "z"): 10, pair("x", "z"): 10, pair("c", "x"): 2}
    return acts, SimilarityGraph(activities=acts, weights={p: v / 10 for p, v in df.items()}, df_freq=df)


def test_split_score_formula() -> None:
    from decomposition.clustering import ScoreWeights, split_score

    acts, sim = _two_triangles()
    s = split_score([["a", "b", "c"], ["x", "y", "z"]], sim, ScoreWeights(modularity=1.0, crossing=0.5, more_clusters=0.05))
    total = 62.0
    q = 2 * (30 / total - (62 / (2 * total)) ** 2)  # each side: 30 inside, degree 60 + 2
    assert s.modularity == pytest.approx(q)
    assert s.crossing_share == pytest.approx(2 / total)
    assert s.score == pytest.approx(q - 0.5 * 2 / total)  # k = 2: no bonus
    three = split_score([["a", "b", "c"], ["x", "y"], ["z"]], sim, ScoreWeights())
    assert three.k == 3 and three.score < s.score  # cutting a triangle costs more than the bonus


def test_selection_picks_best_scoring_valid_split(monkeypatch) -> None:
    import decomposition.clustering as clustering

    acts, sim = _two_triangles()
    good = [["a", "b", "c"], ["x", "y", "z"]]
    bad = [["a", "x"], ["b", "y"], ["c", "z"]]
    calls: list[float] = []

    def fake_detect(activities, s, algorithm, resolution, seed):
        calls.append(resolution)
        if resolution < 0.2:
            return [list(activities)]  # k = 1: invalid
        if resolution < 1.5:
            return bad  # valid, but a poor split; found first
        if resolution < 5:
            return good
        return [[a] for a in activities]  # k = 6 > N: invalid

    monkeypatch.setattr(clustering, "detect_communities", fake_detect)
    for start in (0.3, 1.0, 3.0):
        calls.clear()
        parts = clustering.split_cluster(acts, sim, ClusteringConfig(max_cluster_size=5, resolution=start))
        assert parts == good
        assert len(calls) >= clustering.GRID_SIZE  # the whole grid was evaluated


def test_resolution_grid_is_fixed_and_includes_start() -> None:
    from decomposition.clustering import GRID_SIZE, resolution_grid

    base = resolution_grid(1.0)
    assert len(base) == GRID_SIZE and base[0] == pytest.approx(1 / 16) and base[-1] == pytest.approx(16)
    with_start = resolution_grid(0.5)
    assert len(with_start) == GRID_SIZE + 1 and 0.5 in with_start
    assert set(base) <= set(with_start)


def test_selection_is_deterministic_and_start_independent(log) -> None:
    def parts(resolution: float):
        tree, _ = _tree(log, max_cluster_size=5, resolution=resolution)
        return [sorted(c.activities()) if not isinstance(c, str) else c for c in tree.children]

    assert parts(1.0) == parts(1.0)
    assert parts(0.5) == parts(1.0) == parts(2.0)



# --------------------------------------------------------------------------- #
# Hierarchy cleanup (fix 4)
# --------------------------------------------------------------------------- #
def _fake_split(monkeypatch, first: int) -> None:
    """detect_communities: a 12-activity set splits into [first] + [rest];
    anything smaller splits into halves."""
    import decomposition.clustering as clustering

    def fake(activities, sim, algorithm, resolution, seed):
        acts = list(activities)
        cut = first if len(acts) == 12 else len(acts) // 2
        return [acts[:cut], acts[cut:]]

    monkeypatch.setattr(clustering, "detect_communities", fake)


def _sim(n: int):
    from decomposition.weights import SimilarityGraph

    acts = [f"a{i:02d}" for i in range(n)]
    return SimilarityGraph(activities=acts, weights={})


@pytest.mark.parametrize("size, split", [(8, False), (9, False), (10, True)])
def test_subprocess_with_at_most_n_plus_2_activities_is_not_split(monkeypatch, size: int, split: bool) -> None:
    _fake_split(monkeypatch, first=size)
    tree = build_activity_tree(_sim(12), ClusteringConfig(max_cluster_size=7, flatten_thin=False))
    big = tree.children[0]
    assert isinstance(big, TreeNode) and len(big.activities()) == size
    assert any(isinstance(c, TreeNode) for c in big.children) == split
    if not split:
        assert len(big.children) == size  # shown as one view


def test_root_is_still_split_above_n(monkeypatch) -> None:
    _fake_split(monkeypatch, first=4)
    tree = build_activity_tree(_sim(8), ClusteringConfig(max_cluster_size=7, flatten_thin=False))
    assert any(isinstance(c, TreeNode) for c in tree.children)  # 8 > N at the root: split


def test_slack_zero_restores_the_old_rule(monkeypatch) -> None:
    _fake_split(monkeypatch, first=8)
    tree = build_activity_tree(_sim(12), ClusteringConfig(max_cluster_size=7, split_slack=0, flatten_thin=False))
    assert any(isinstance(c, TreeNode) for c in tree.children[0].children)


def _t(id_: str, *children):
    return TreeNode(id=id_, children=list(children))


def _shape(node):
    return [(_shape(c) if isinstance(c, TreeNode) else c) for c in node.children]


def _ids(node):
    return [t.id for t in node.subtrees()]


def test_flatten_subprocess_with_at_most_two_nodes() -> None:
    from decomposition.clustering import cleanup_tree

    root = _t("root", _t("sp::1", "a", "b", "c", "d"), _t("sp::2", "e", "f"))
    flattened, _ = cleanup_tree(root, max_view=7)
    assert flattened == 1
    assert _shape(root) == [["a", "b", "c", "d"], "e", "f"]


def test_flatten_subprocess_with_exactly_one_child_subprocess() -> None:
    from decomposition.clustering import cleanup_tree

    root = _t("root", _t("sp::1", _t("sp::1.1", "a", "b", "c"), "d"), _t("sp::2", "e", "f", "g"))
    cleanup_tree(root, max_view=7)
    assert _shape(root) == [["a", "b", "c"], "d", ["e", "f", "g"]]
    assert _ids(root) == ["root", "sp::1", "sp::2"]  # renumbered


def test_flatten_collapses_whole_chains_bottom_up() -> None:
    from decomposition.clustering import cleanup_tree

    root = _t("root", _t("sp::1", _t("sp::1.1", _t("sp::1.1.1", "a", "b", "c"), "d")), "e")
    flattened, renamed = cleanup_tree(root, max_view=7)
    assert flattened == 2
    assert _shape(root) == [["a", "b", "c"], "d", "e"]
    assert renamed == {"sp::1.1.1": "sp::1"}


def test_flatten_never_breaks_the_view_size_limit() -> None:
    from decomposition.clustering import cleanup_tree

    root = _t("root", _t("sp::1", "a", "b", "c"), _t("sp::2", "d", "e"), "f")
    flattened, _ = cleanup_tree(root, max_view=3)  # 3 - 1 + 2 = 4 > 3: keep sp::2
    assert flattened == 0
    assert _shape(root) == [["a", "b", "c"], ["d", "e"], "f"]


def test_cleanup_keeps_warnings_on_final_ids(monkeypatch) -> None:
    import decomposition.clustering as clustering

    def fake(activities, sim, algorithm, resolution, seed):
        a = list(activities)
        if len(a) == 20:
            return [a[:2], a[2:]]  # thin 2-activity cluster first -> flattened -> ids shift
        return [a]  # cannot split further -> warning on the big cluster

    monkeypatch.setattr(clustering, "detect_communities", fake)
    warnings: list[str] = []
    tree = build_activity_tree(_sim(20), ClusteringConfig(max_cluster_size=7), warnings)
    ids = {t.id for t in tree.subtrees()}
    assert warnings and all(any(f"'{i}'" in w for i in ids) for w in warnings)


@pytest.mark.parametrize("name", ["repairExample.csv", "repairExample.xes", "running-example.xes"])
def test_pipeline_has_no_thin_subprocesses(name: str) -> None:
    from tests.conftest import SAMPLES

    g = run_pipeline(load_file(SAMPLES / name, name), DecomposeParams(dataset_id="x"))
    for sp in (n for n in g.nodes if n.type == "subprocess"):
        kids = [n for n in g.nodes if n.parent == sp.id]
        assert len(kids) > 2 and sum(k.type == "subprocess" for k in kids) != 1


def test_rename_ids_does_not_chain() -> None:
    from decomposition.clustering import rename_ids

    text = "'sp::3' and 'sp::2' and 'sp::2.1'"
    assert rename_ids(text, {"sp::3": "sp::2", "sp::2": "sp::1", "sp::2.1": "sp::1.1"}) == "'sp::2' and 'sp::1' and 'sp::1.1'"
