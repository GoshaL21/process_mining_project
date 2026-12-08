"""Method step 3: recursive community detection -> activity tree.

Sources:
* Activity tree as the hierarchy (leaves = activities, inner nodes =
  subprocesses) -> FlexHMiner, Lu, Gal & Reijers (2020), arXiv 2010.08302.
* Graph clustering of activities -> Sun & Bauer (2016).
* Leiden algorithm -> Traag, Waltman & van Eck (2019), "From Louvain to
  Leiden: guaranteeing well-connected communities" (leidenalg library);
  Louvain -> Blondel et al. (2008) (igraph ``community_multilevel``).
* Modularity as the quality of a partition -> Newman & Girvan (2004),
  weighted form Newman (2004).
* ADDED by us: recursive top-down splitting with a size limit N and a depth
  limit; hierarchy cleanup (a subprocess with <= N + 2 activities is not
  split again; thin subprocesses are flattened into their parent, see
  ``cleanup_tree``); the resolution *selection*: run Leiden on a log-spaced grid of
  resolutions, keep the splits with 2..N clusters and pick the one with the
  best combined score (``split_score``); if no grid point is valid, a
  bisection search for any 2..N split is the fallback.
"""

from __future__ import annotations

import math
import random
import re
from dataclasses import dataclass, field
from typing import Literal

import igraph as ig
import leidenalg

from decomposition.weights import SimilarityGraph, pair

Algorithm = Literal["leiden", "louvain"]

_MAX_RESOLUTION_STEPS = 20
_RESOLUTION_FACTOR = 1.6
GRID_SIZE = 13  # resolutions tried per split
GRID_SPAN = 16.0  # grid goes from resolution / span to resolution * span


@dataclass
class TreeNode:
    """Inner node of the activity tree. ``children`` mixes sub-trees and
    activity labels (leaves)."""

    id: str
    children: list[TreeNode | str] = field(default_factory=list)

    def activities(self) -> list[str]:
        """All activities below this node (depth-first order)."""
        out: list[str] = []
        for c in self.children:
            out.extend(c.activities() if isinstance(c, TreeNode) else [c])
        return out

    def subtrees(self) -> list[TreeNode]:
        """This node and all descendants that are subprocesses (pre-order)."""
        out = [self]
        for c in self.children:
            if isinstance(c, TreeNode):
                out.extend(c.subtrees())
        return out


@dataclass(frozen=True)
class ScoreWeights:
    """Coefficients of ``split_score`` (mirrors ``app.schemas.SelectionWeights``)."""

    modularity: float = 1.0
    crossing: float = 0.5
    more_clusters: float = 0.05


@dataclass
class ClusteringConfig:
    max_cluster_size: int = 7
    max_depth: int = 3
    algorithm: Algorithm = "leiden"
    resolution: float = 1.0  # extra grid point; also the start of the fallback search
    seed: int = 42
    score: ScoreWeights = field(default_factory=ScoreWeights)
    grid_size: int = GRID_SIZE
    grid_span: float = GRID_SPAN
    # A subprocess (not the root) with at most max_cluster_size + split_slack
    # activities is shown as one view instead of being split again.
    split_slack: int = 2
    # Flatten subprocesses whose view has exactly one child subprocess or <= 2 nodes.
    flatten_thin: bool = True


def detect_communities(
    activities: list[str],
    sim: SimilarityGraph,
    algorithm: Algorithm,
    resolution: float,
    seed: int,
) -> list[list[str]]:
    """One run of community detection on the subgraph induced by ``activities``."""
    index = {a: i for i, a in enumerate(activities)}
    edges, weights = [], []
    for i, a in enumerate(activities):
        for b in activities[i + 1 :]:
            w = sim.weight(a, b)
            if w > 0:
                edges.append((index[a], index[b]))
                weights.append(w)
    g = ig.Graph(n=len(activities), edges=edges)
    g.es["weight"] = weights

    if algorithm == "leiden":
        part = leidenalg.find_partition(
            g,
            leidenalg.RBConfigurationVertexPartition,
            weights="weight" if weights else None,
            resolution_parameter=resolution,
            seed=seed,
        )
        groups = [list(c) for c in part]
    else:
        random.seed(seed)
        ig.set_random_number_generator(random)
        groups = [list(c) for c in g.community_multilevel(weights="weight" if weights else None, resolution=resolution)]

    clusters = [sorted(activities[i] for i in grp) for grp in groups if grp]
    # deterministic order: bigger clusters first, then alphabetically
    return sorted(clusters, key=lambda c: (-len(c), c[0]))


def resolution_grid(extra: float, size: int = GRID_SIZE, span: float = GRID_SPAN) -> list[float]:
    """Fixed grid of ``size`` log-spaced resolutions from 1/span to span, plus
    ``extra`` (the user's resolution) if it is not already on it.

    The grid is fixed rather than centred on ``extra``: a centred grid shifts
    with the start value and can step over a narrow good band (on Sepsis,
    start 0.5 and 2.0 gave one result and 1.0 another). With a fixed grid the
    start resolution can only add a candidate, never remove one.
    """
    if size <= 1:
        grid = [1.0]
    else:
        lo, hi = -math.log(span), math.log(span)
        grid = [math.exp(lo + i * (hi - lo) / (size - 1)) for i in range(size)]
    if all(abs(math.log(extra / g)) > 1e-9 for g in grid):
        grid.append(extra)
    return sorted(grid)


@dataclass(frozen=True)
class SplitScore:
    score: float
    modularity: float
    crossing_share: float
    k: int


def split_score(parts: list[list[str]], sim: SimilarityGraph, weights: ScoreWeights) -> SplitScore:
    """Combined quality of one split (ADDED by us; formula in docs/SOURCES.md).

    score = w_mod * Q_w - w_cross * X_w + w_k * [k >= 3]

    * Q_w: weighted modularity (Newman 2004) of the split on the undirected
      graph of directly-follows frequencies between the cluster's activities.
    * X_w: share of that DF frequency running between different clusters.
    * [k >= 3]: small preference for 3..N clusters over a plain 2-way split.

    Falls back to the similarity weights when there are no DF counts (e.g.
    directly-follows weight 0).
    """
    member = {a: i for i, part in enumerate(parts) for a in part}
    acts = list(member)
    source = sim.df_freq if sim.df_freq else sim.weights
    total = 0.0
    inside = [0.0] * len(parts)
    degree = [0.0] * len(parts)
    for i, a in enumerate(acts):
        for b in acts[i + 1 :]:
            w = float(source.get(pair(a, b), 0))
            if w <= 0:
                continue
            total += w
            ca, cb = member[a], member[b]
            degree[ca] += w
            degree[cb] += w
            if ca == cb:
                inside[ca] += w
    k = len(parts)
    if total <= 0:
        return SplitScore(score=weights.more_clusters * (k >= 3), modularity=0.0, crossing_share=0.0, k=k)
    q = sum(inside[c] / total - (degree[c] / (2 * total)) ** 2 for c in range(k))
    crossing = 1.0 - sum(inside) / total
    score = weights.modularity * q - weights.crossing * crossing + weights.more_clusters * (k >= 3)
    return SplitScore(score=score, modularity=q, crossing_share=crossing, k=k)


def split_cluster(
    activities: list[str], sim: SimilarityGraph, cfg: ClusteringConfig
) -> list[list[str]]:
    """Split ``activities`` into 2..max_cluster_size communities, if possible.

    Runs community detection (fixed seed, so deterministic) for every
    resolution on a fixed log-spaced grid (plus ``cfg.resolution``), keeps the
    distinct splits with 2..N clusters and returns the one with the highest
    ``split_score`` (ties: the lower resolution). If no grid point gives a
    valid split, ``search_resolution`` (bisection) is used instead.
    """
    best: tuple[float, list[list[str]]] | None = None
    seen: set[tuple[tuple[str, ...], ...]] = set()
    for resolution in resolution_grid(cfg.resolution, cfg.grid_size, cfg.grid_span):
        parts = detect_communities(activities, sim, cfg.algorithm, resolution, cfg.seed)
        if not 2 <= len(parts) <= cfg.max_cluster_size:
            continue
        signature = tuple(tuple(p) for p in parts)
        if signature in seen:
            continue
        seen.add(signature)
        score = split_score(parts, sim, cfg.score).score
        if best is None or score > best[0] + 1e-12:
            best = (score, parts)
    if best is not None:
        return best[1]
    return search_resolution(activities, sim, cfg)


def search_resolution(
    activities: list[str], sim: SimilarityGraph, cfg: ClusteringConfig
) -> list[list[str]]:
    """Fallback: find *any* resolution giving 2..max_cluster_size communities.

    Higher resolution -> more, smaller communities. Starting from
    ``cfg.resolution`` we multiply/divide by a constant until we either hit
    2 <= k <= N, or have one resolution giving too few (k < 2) and one giving
    too many (k > N) communities; then we bisect between them (geometric
    mean), because k can jump over the whole target range between two
    factor steps. If no resolution works we return the split with the fewest
    communities >= 2, or ``[activities]`` if no split exists at all.
    """
    resolution = cfg.resolution
    too_low: float | None = None  # largest resolution seen with k < 2
    too_high: float | None = None  # smallest resolution seen with k > N
    best: list[list[str]] | None = None
    for _ in range(_MAX_RESOLUTION_STEPS):
        parts = detect_communities(activities, sim, cfg.algorithm, resolution, cfg.seed)
        k = len(parts)
        if 2 <= k <= cfg.max_cluster_size:
            return parts
        if k >= 2 and (best is None or k < len(best)):
            best = parts
        if k < 2:
            too_low = resolution if too_low is None else max(too_low, resolution)
        else:
            too_high = resolution if too_high is None else min(too_high, resolution)
        if too_low is not None and too_high is not None:
            resolution = (too_low * too_high) ** 0.5  # bisect on a log scale
        else:
            resolution = resolution * _RESOLUTION_FACTOR if k < 2 else resolution / _RESOLUTION_FACTOR
    return best if best is not None else [activities]


def build_activity_tree(
    sim: SimilarityGraph, cfg: ClusteringConfig, warnings: list[str] | None = None
) -> TreeNode:
    """Top-down recursive clustering into an activity tree (FlexHMiner-style).

    * A view (the root or a subprocess) is split while it has more than
      ``max_cluster_size`` activities and the depth limit allows it.
    * Clusters of one activity become plain activity leaves, not subprocesses.
    * Subprocess ids encode their path: ``sp::1``, ``sp::1.2``, ...
    """
    warnings = warnings if warnings is not None else []
    root = TreeNode(id="root")
    _split_into(root, sorted(sim.activities), sim, cfg, depth=0, path="", warnings=warnings)
    if cfg.flatten_thin:
        _, renamed = cleanup_tree(root, cfg.max_cluster_size)
        warnings[:] = [rename_ids(w, renamed) for w in warnings]  # point at the final ids
    return root


def rename_ids(text: str, renamed: dict[str, str]) -> str:
    """Replace quoted subprocess ids in one pass (so sp::3 -> sp::2 -> sp::1 cannot chain)."""
    if not renamed:
        return text
    return re.sub(r"'(sp::[0-9.]+)'", lambda m: f"'{renamed.get(m.group(1), m.group(1))}'", text)


def is_thin(node: TreeNode) -> bool:
    """A subprocess whose view adds a click but little structure: exactly one
    child subprocess, or at most 2 nodes in total."""
    n_sub = sum(isinstance(c, TreeNode) for c in node.children)
    return n_sub == 1 or len(node.children) <= 2


def cleanup_tree(root: TreeNode, max_view: int) -> tuple[int, dict[str, str]]:
    """Flatten thin subprocesses into their parent (ADDED by us).

    Bottom-up, so whole chains collapse. A thin child is replaced by its own
    children only if the parent's view then still has at most ``max_view``
    nodes; otherwise it is kept, so the per-view size limit is never broken.
    Subprocess ids are renumbered afterwards (``sp::1``, ``sp::1.2``, ...).
    Returns the number of flattened subprocesses and the old -> new id map.
    """

    def visit(node: TreeNode) -> int:
        flattened = sum(visit(c) for c in node.children if isinstance(c, TreeNode))
        changed = True
        while changed:
            changed = False
            for i, child in enumerate(node.children):
                if not isinstance(child, TreeNode) or not is_thin(child):
                    continue
                if len(node.children) - 1 + len(child.children) > max_view:
                    continue
                node.children[i : i + 1] = child.children
                flattened += 1
                changed = True
                break
        return flattened

    flattened = visit(root)
    renamed: dict[str, str] = {}
    _renumber(root, "", renamed)
    return flattened, renamed


def _renumber(node: TreeNode, path: str, renamed: dict[str, str]) -> None:
    counter = 0
    for child in node.children:
        if isinstance(child, TreeNode):
            counter += 1
            child_path = f"{path}.{counter}" if path else str(counter)
            new_id = f"sp::{child_path}"
            if child.id != new_id:
                renamed[child.id] = new_id
            child.id = new_id
            _renumber(child, child_path, renamed)


def _split_into(
    node: TreeNode,
    activities: list[str],
    sim: SimilarityGraph,
    cfg: ClusteringConfig,
    depth: int,
    path: str,
    warnings: list[str],
) -> None:
    # The root is split as soon as it exceeds N; a subprocess only beyond N + slack:
    # splitting a cluster of 8-9 activities into tiny parts adds clicks, not clarity.
    limit = cfg.max_cluster_size if depth == 0 else cfg.max_cluster_size + cfg.split_slack
    if len(activities) <= limit:
        node.children = list(activities)
        return
    if depth >= cfg.max_depth:
        node.children = list(activities)
        warnings.append(
            f"'{node.id}' keeps {len(activities)} activities (> {cfg.max_cluster_size}): depth limit {cfg.max_depth} reached."
        )
        return

    parts = split_cluster(activities, sim, cfg)
    if len(parts) == 1:
        node.children = list(activities)
        warnings.append(f"'{node.id}' ({len(activities)} activities) could not be split further.")
        return
    if len(parts) > cfg.max_cluster_size:
        warnings.append(
            f"'{node.id}' has {len(parts)} clusters (> {cfg.max_cluster_size}); no resolution gave fewer."
        )

    counter = 0
    for part in parts:
        if len(part) == 1:
            node.children.append(part[0])
            continue
        counter += 1
        child_path = f"{path}.{counter}" if path else str(counter)
        child = TreeNode(id=f"sp::{child_path}")
        node.children.append(child)
        _split_into(child, part, sim, cfg, depth + 1, child_path, warnings)
