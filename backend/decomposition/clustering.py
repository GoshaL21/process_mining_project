"""Method step 3: recursive community detection -> activity tree.

Sources:
* Activity tree as the hierarchy (leaves = activities, inner nodes =
  subprocesses) -> FlexHMiner, Lu, Gal & Reijers (2020), arXiv 2010.08302.
* Graph clustering of activities -> Sun & Bauer (2016).
* Leiden algorithm -> Traag, Waltman & van Eck (2019), "From Louvain to
  Leiden: guaranteeing well-connected communities" (leidenalg library);
  Louvain -> Blondel et al. (2008) (igraph ``community_multilevel``).
* ADDED by us: recursive top-down splitting with a size limit N and a depth
  limit, and the automatic resolution search that aims for 2..N clusters per
  split so every view stays readable.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Literal

import igraph as ig
import leidenalg

from decomposition.weights import SimilarityGraph

Algorithm = Literal["leiden", "louvain"]

_MAX_RESOLUTION_STEPS = 20
_RESOLUTION_FACTOR = 1.6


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


@dataclass
class ClusteringConfig:
    max_cluster_size: int = 7
    max_depth: int = 3
    algorithm: Algorithm = "leiden"
    resolution: float = 1.0
    seed: int = 42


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


def split_cluster(
    activities: list[str], sim: SimilarityGraph, cfg: ClusteringConfig
) -> list[list[str]]:
    """Split ``activities`` into 2..max_cluster_size communities if possible.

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
    return root


def _split_into(
    node: TreeNode,
    activities: list[str],
    sim: SimilarityGraph,
    cfg: ClusteringConfig,
    depth: int,
    path: str,
    warnings: list[str],
) -> None:
    if len(activities) <= cfg.max_cluster_size:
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
