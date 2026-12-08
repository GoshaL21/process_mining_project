"""Parameter sweep on one medium log (default: Sepsis).

Grid: max activities per view (5, 7, 10) x extra resolution (0.5, 1, 2)
      x weights directly-follows/co-occurrence (1.0/0.0, 0.8/0.2, 0.5/0.5).
Plus a seed-stability check of the default setting (20 seeds).

Outputs (experiments/results/):
  sweep_<log>.csv, seed_stability_<log>.csv
  plots/sweep_modularity.png       modularity vs max activities per view
  plots/sweep_readability.png      largest view and crossing edges vs max activities per view
  plots/sweep_resolution_heatmap.png  modularity over extra resolution x weights

The "resolution" parameter is an extra point on the fixed resolution grid
that the clustering searches (see docs/SOURCES.md); before that search it was
the start of a first-hit search, which is what the baseline sweep measured.

Usage: backend/.venv/bin/python -I experiments/sweep.py [--log sepsis] [--results-dir DIR]
"""

from __future__ import annotations

import argparse
import csv
import itertools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # run with python -I: add this folder explicitly

from common import (  # noqa: E402
    RESULTS, ROOT, SERIES_COLORS, SERIES_MARKERS, TEXT_PRIMARY, TEXT_SECONDARY, import_log, load_config, setup_matplotlib,
)

from app.schemas import DecomposeParams, EdgeWeights  # noqa: E402
from decomposition import run_pipeline  # noqa: E402

MAX_SIZES = [5, 7, 10]
RESOLUTIONS = [0.5, 1.0, 2.0]
WEIGHTS = [(1.0, 0.0), (0.8, 0.2), (0.5, 0.5)]
SEEDS = range(20)


def weight_label(w: tuple[float, float]) -> str:
    return f"DF {w[0]:.1f} / CO {w[1]:.1f}"


def top_partition(graph) -> frozenset[frozenset[str]]:
    """Top-level clusters as sets of activity labels (for stability comparison)."""
    parent = {n.id: n.parent for n in graph.nodes}
    groups: dict[str, set[str]] = {}
    for n in graph.nodes:
        if n.type != "activity":
            continue
        cur = n.id
        while parent.get(cur) is not None:
            cur = parent[cur]
        groups.setdefault(cur, set()).add(n.label)
    return frozenset(frozenset(g) for g in groups.values())


def run(log_name: str, out_dir: Path = RESULTS) -> int:
    spec = next(s for s in load_config(ROOT / "experiments" / "config.toml") if s.name == log_name)
    data, _ = import_log(spec)
    rows = []
    for size, res, w in itertools.product(MAX_SIZES, RESOLUTIONS, WEIGHTS):
        params = DecomposeParams(
            dataset_id=log_name, max_cluster_size=size, resolution=res,
            weights=EdgeWeights(directly_follows=w[0], co_occurrence=w[1]),
            activity_threshold=spec.activity_threshold, edge_threshold=spec.edge_threshold,
        )
        g = run_pipeline(data, params)
        m = g.metrics
        rows.append({
            "max_cluster_size": size, "resolution": res, "w_df": w[0], "w_co": w[1],
            "top_nodes": m.top_level_nodes, "max_nodes_per_view": m.max_nodes_per_view,
            "max_edges_per_view": m.max_edges_per_view, "subprocesses": m.num_subprocesses,
            "hierarchy_depth": m.hierarchy_depth, "modularity": m.modularity,
            "crossing_edges": m.crossing_edges,
            "crossing_share": m.crossing_share, "crossing_frequency_share": m.crossing_frequency_share,
            "avg_clicks": m.avg_clicks_to_activity,
            "top_partition": " | ".join(sorted(", ".join(sorted(c)) for c in top_partition(g))),
            "warnings": " | ".join(g.warnings),
        })
    out = out_dir / f"sweep_{log_name}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        wr = csv.DictWriter(fh, fieldnames=list(rows[0]))
        wr.writeheader()
        wr.writerows(rows)

    # seed stability of the default setting
    parts = {}
    for seed in SEEDS:
        g = run_pipeline(data, DecomposeParams(dataset_id=log_name, random_seed=seed))
        parts[seed] = (top_partition(g), g.metrics.modularity)
    distinct = {p for p, _ in parts.values()}
    with (out_dir / f"seed_stability_{log_name}.csv").open("w", newline="", encoding="utf-8") as fh:
        wr = csv.writer(fh)
        wr.writerow(["seed", "modularity", "partition_id"])
        ids = {p: i for i, p in enumerate(sorted(distinct, key=lambda p: sorted(sorted(c) for c in p)))}
        for seed, (p, q) in parts.items():
            wr.writerow([seed, q, ids[p]])

    plot(rows, log_name, out_dir)
    print(f"{len(rows)} runs -> {out.relative_to(ROOT)}; default setting: {len(distinct)} distinct top-level partition(s) over {len(SEEDS)} seeds")
    return 0


def plot(rows: list[dict], log_name: str, out_dir: Path = RESULTS) -> None:
    plt = setup_matplotlib()
    import numpy as np

    plots = out_dir / "plots"
    plots.mkdir(parents=True, exist_ok=True)
    at_res1 = [r for r in rows if r["resolution"] == 1.0]

    # 1) modularity vs max activities per view, one line per weight combination
    fig, ax = plt.subplots(figsize=(6, 3.6))
    for i, w in enumerate(WEIGHTS):
        pts = [r for r in at_res1 if (r["w_df"], r["w_co"]) == w]
        xs, ys = [r["max_cluster_size"] for r in pts], [r["modularity"] or 0 for r in pts]
        ax.plot(xs, ys, color=SERIES_COLORS[i], marker=SERIES_MARKERS[i], label=weight_label(w))
        ax.annotate(weight_label(w), (xs[-1], ys[-1]), xytext=(6, 0), textcoords="offset points",
                    va="center", fontsize=8, color=TEXT_PRIMARY)
    ax.set_xticks(MAX_SIZES)
    ax.set_xlim(min(MAX_SIZES) - 0.5, max(MAX_SIZES) + 3.2)
    ax.set_xlabel("Max activities per view (N)")
    ax.set_ylabel("Modularity of top-level clusters")
    ax.set_title(f"{log_name}: cluster quality vs. view size (resolution 1.0)")
    ax.legend(loc="center left", fontsize=8)  # empty middle band; keeps the lines clear
    fig.savefig(plots / "sweep_modularity.png")
    plt.close(fig)

    # 2) readability: largest view vs N (left) and share of crossing edges vs N (right) - two charts, no dual axis
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.6), sharex=True, layout="constrained")
    for i, w in enumerate(WEIGHTS):
        pts = [r for r in at_res1 if (r["w_df"], r["w_co"]) == w]
        xs = [r["max_cluster_size"] for r in pts]
        axes[0].plot(xs, [r["max_nodes_per_view"] for r in pts], color=SERIES_COLORS[i], marker=SERIES_MARKERS[i], label=weight_label(w))
        axes[1].plot(xs, [r["crossing_share"] or 0 for r in pts], color=SERIES_COLORS[i], marker=SERIES_MARKERS[i], label=weight_label(w))
    axes[0].plot(MAX_SIZES, MAX_SIZES, color=TEXT_SECONDARY, linestyle="--", linewidth=1)
    axes[0].annotate("limit N", (MAX_SIZES[-1], MAX_SIZES[-1]), xytext=(-44, 4), textcoords="offset points", fontsize=8, color=TEXT_SECONDARY)
    axes[0].set_title("Largest view (nodes)")
    axes[0].set_xlabel("Max activities per view (N)")
    axes[1].set_title("Share of DF edges crossing subprocesses")
    axes[1].set_xlabel("Max activities per view (N)")
    axes[1].set_ylim(0, 1)
    axes[1].yaxis.set_major_formatter(plt.matplotlib.ticker.PercentFormatter(1.0))
    for ax in axes:
        ax.set_xticks(MAX_SIZES)
    axes[0].legend(loc="upper left", fontsize=8)
    fig.suptitle(f"{log_name}: readability vs. coupling (resolution 1.0)", fontweight="bold", fontsize=11)
    fig.savefig(plots / "sweep_readability.png")
    plt.close(fig)

    # 3) heatmap: modularity over start resolution x weights (N = 7), single-hue sequential scale
    grid = np.array([[next(r["modularity"] or 0 for r in rows if r["max_cluster_size"] == 7 and r["resolution"] == res and (r["w_df"], r["w_co"]) == w)
                      for res in RESOLUTIONS] for w in WEIGHTS])
    fig, ax = plt.subplots(figsize=(5.2, 3.2))
    im = ax.imshow(grid, cmap="Blues", vmin=0, vmax=max(0.5, float(grid.max())), aspect="auto")
    ax.set_xticks(range(len(RESOLUTIONS)), [f"{r:g}" for r in RESOLUTIONS])
    ax.set_yticks(range(len(WEIGHTS)), [weight_label(w) for w in WEIGHTS])
    ax.set_xlabel("Extra resolution")
    ax.grid(False)
    for (i, j), v in np.ndenumerate(grid):
        ax.text(j, i, f"{v:.2f}", ha="center", va="center", fontsize=9,
                color="#ffffff" if v > 0.6 * im.get_clim()[1] else TEXT_PRIMARY)
    fig.colorbar(im, ax=ax, label="Modularity", shrink=0.85)
    ax.set_title(f"{log_name}: modularity (N = 7)")
    fig.savefig(plots / "sweep_resolution_heatmap.png")
    plt.close(fig)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--log", default="sepsis")
    ap.add_argument("--results-dir", type=Path, default=RESULTS, help="output folder (default: experiments/results)")
    a = ap.parse_args()
    sys.exit(run(a.log, a.results_dir.resolve()))
