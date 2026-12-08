"""Method step 2: similarity (edge weights) between activities for clustering.

The clustering graph is *undirected*: one weight per unordered activity pair,
combined from up to three components, each normalised to [0, 1]:

* directly-follows   (df(a,b) + df(b,a)) / max over all pairs
* co-occurrence      Jaccard index of the sets of cases containing a and b
* name similarity    Jaccard index of the word tokens of the two labels

combined(a,b) = (w_df*df + w_co*co + w_name*name) / (w_df + w_co + w_name)

Sources:
* Clustering activities on a weighted graph derived from the mined DFG
  -> Sun & Bauer (2016), graph-clustering-based abstraction.
* Combining name-based (semantic) similarity with structural similarity
  -> Patent US 12,591,599 "Semantic clustering for process discovery graphs".
* ADDED by us: the co-occurrence component (case-level Jaccard), the
  configurable linear combination, and the lexical token-Jaccard as a
  dependency-free stand-in for embedding-based name similarity.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from app.schemas import EdgeWeights
from importers.base import ACTIVITY_COL, CASE_COL

Pair = tuple[str, str]  # always stored sorted: (min, max)
Similarity = dict[Pair, float]

_STOPWORDS = {"a", "an", "the", "of", "to", "for", "and", "or", "in", "on", "by", "with"}


def pair(a: str, b: str) -> Pair:
    """Canonical (sorted) key of an unordered activity pair."""
    return (a, b) if a <= b else (b, a)


@dataclass
class SimilarityGraph:
    """Undirected weighted activity graph used by the clustering step."""

    activities: list[str]
    weights: Similarity
    components: dict[str, Similarity] = field(default_factory=dict)  # kept for inspection / report
    # raw symmetric directly-follows counts (no self-loops); used to score splits
    df_freq: dict[Pair, int] = field(default_factory=dict)

    def weight(self, a: str, b: str) -> float:
        return self.weights.get(pair(a, b), 0.0)


def symmetric_df(dfg: dict[tuple[str, str], int]) -> dict[Pair, int]:
    """df(a,b) + df(b,a) per unordered pair, without self-loops."""
    sym: dict[Pair, int] = defaultdict(int)
    for (a, b), freq in dfg.items():
        if a != b:  # self-loops say nothing about which *other* activity belongs together
            sym[pair(a, b)] += freq
    return dict(sym)


def directly_follows_similarity(dfg: dict[tuple[str, str], int]) -> Similarity:
    """Symmetrised directly-follows frequency, normalised by the maximum pair."""
    sym = symmetric_df(dfg)
    top = max(sym.values(), default=0)
    return {p: f / top for p, f in sym.items()} if top else {}


def cooccurrence_similarity(log: pd.DataFrame) -> Similarity:
    """Jaccard index |cases(a) ∩ cases(b)| / |cases(a) ∪ cases(b)| for every pair.

    Computed with a boolean case x activity matrix, so it is O(#activities^2)
    after one pass over the log (fine for logs with hundreds of activities).
    """
    present = pd.crosstab(log[CASE_COL], log[ACTIVITY_COL]).gt(0)
    acts = list(present.columns)
    m = present.to_numpy(dtype=np.int64)
    inter = m.T @ m
    sizes = m.sum(axis=0)
    union = sizes[:, None] + sizes[None, :] - inter
    out: Similarity = {}
    for i in range(len(acts)):
        for j in range(i + 1, len(acts)):
            if inter[i, j] > 0:
                out[pair(acts[i], acts[j])] = float(inter[i, j] / union[i, j])
    return out


def _tokens(label: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", label.lower()) if t not in _STOPWORDS}


def name_similarity(activities: list[str]) -> Similarity:
    """Lexical similarity of activity labels (token-set Jaccard).

    Placeholder for embedding-based semantic similarity (patent US 12,591,599);
    the function signature stays the same when embeddings are plugged in.
    """
    toks = {a: _tokens(a) for a in activities}
    out: Similarity = {}
    for i, a in enumerate(activities):
        for b in activities[i + 1 :]:
            union = toks[a] | toks[b]
            if union:
                sim = len(toks[a] & toks[b]) / len(union)
                if sim > 0:
                    out[pair(a, b)] = sim
    return out


def build_similarity_graph(
    log: pd.DataFrame,
    dfg: dict[tuple[str, str], int],
    weights: EdgeWeights,
) -> SimilarityGraph:
    """Combine the enabled components into one weight per activity pair."""
    activities = sorted(log[ACTIVITY_COL].unique())
    components: dict[str, tuple[float, Similarity]] = {}
    if weights.directly_follows > 0:
        components["directly_follows"] = (weights.directly_follows, directly_follows_similarity(dfg))
    if weights.co_occurrence > 0:
        components["co_occurrence"] = (weights.co_occurrence, cooccurrence_similarity(log))
    if weights.name_similarity > 0:
        components["name_similarity"] = (weights.name_similarity, name_similarity(activities))

    total = sum(coef for coef, _ in components.values())
    combined: Similarity = defaultdict(float)
    for coef, sim in components.values():
        for p, v in sim.items():
            combined[p] += coef * v / total

    return SimilarityGraph(
        activities=activities,
        weights={p: v for p, v in combined.items() if v > 0},
        components={name: sim for name, (_, sim) in components.items()},
        df_freq=symmetric_df(dfg),
    )
