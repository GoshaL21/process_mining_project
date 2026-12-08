"""Run the decomposition on every log in experiments/config.toml.

Outputs (experiments/results/):
  metrics.csv           before (flat DFG) / after (decomposition) metrics per log
  runtime.csv           seconds per stage: import, dfg, clustering, abstraction, naming, metrics
  graphs/<log>.json     the decomposed ProcessGraph (same JSON as POST /decompose)
  hierarchies.md        readable list of every subprocess and its activities
  plots/before_after_view_size.png
  screenshots/<log>/    UI screenshots (with --screenshots; needs backend + `npm run dev`)

Usage (from the repo root, with the backend virtualenv):
  backend/.venv/bin/python experiments/run_all.py                 # all logs that exist
  backend/.venv/bin/python experiments/run_all.py --only sepsis bpi2012
  backend/.venv/bin/python experiments/run_all.py --screenshots
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # run with python -I: add this folder explicitly

from common import RESULTS, ROOT, SERIES_COLORS, SERIES_MARKERS, SLOW_SECONDS, TEXT_SECONDARY, LogSpec, import_log, load_config, setup_matplotlib

from app.schemas import DecomposeParams, ProcessGraph  # noqa: E402  (path set in common)
from decomposition import run_pipeline  # noqa: E402

STAGES = ["import", "dfg", "clustering", "abstraction", "naming", "metrics"]
METRIC_COLUMNS = [
    "log", "size", "cases", "events", "activities", "variants",
    "flat_nodes", "flat_edges", "flat_density",
    "top_nodes", "top_edges", "max_nodes_per_view", "max_edges_per_view",
    "subprocesses", "hierarchy_depth", "modularity", "crossing_edges", "crossing_share",
    "crossing_frequency_share", "avg_clicks",
    "activity_threshold", "edge_threshold", "warnings",
]


def decompose(spec: LogSpec, data, namer) -> tuple[ProcessGraph, ProcessGraph, dict[str, float]]:
    base = dict(
        dataset_id=spec.name,
        activity_threshold=spec.activity_threshold,
        edge_threshold=spec.edge_threshold,
        llm_naming=spec.llm_naming,
    )
    flat = run_pipeline(data, DecomposeParams(mode="flat", **base))
    timings: dict[str, float] = {}
    graph = run_pipeline(data, DecomposeParams(mode="decomposed", **base), namer=namer, timings=timings)
    return flat, graph, timings


def metric_row(spec: LogSpec, flat: ProcessGraph, graph: ProcessGraph) -> dict[str, object]:
    s, fm, m = graph.log_summary, flat.metrics, graph.metrics
    return {
        "log": spec.name, "size": spec.size,
        "cases": s.num_cases, "events": s.num_events, "activities": s.num_activities, "variants": s.num_variants,
        "flat_nodes": fm.top_level_nodes, "flat_edges": fm.top_level_edges, "flat_density": fm.density,
        "top_nodes": m.top_level_nodes, "top_edges": m.top_level_edges,
        "max_nodes_per_view": m.max_nodes_per_view, "max_edges_per_view": m.max_edges_per_view,
        "subprocesses": m.num_subprocesses, "hierarchy_depth": m.hierarchy_depth,
        "modularity": m.modularity, "crossing_edges": m.crossing_edges,
        "crossing_share": m.crossing_share, "crossing_frequency_share": m.crossing_frequency_share,
        "avg_clicks": m.avg_clicks_to_activity,
        "activity_threshold": spec.activity_threshold, "edge_threshold": spec.edge_threshold,
        "warnings": " | ".join(w for w in graph.warnings if "lifecycle" not in w),
    }


def hierarchy_markdown(spec: LogSpec, graph: ProcessGraph) -> str:
    """Indented list of subprocesses with their activities (most frequent first)."""
    lines = [f"## {spec.name}", ""]
    by_parent: dict[str | None, list] = {}
    for n in graph.nodes:
        if n.type in ("activity", "subprocess"):
            by_parent.setdefault(n.parent, []).append(n)

    def walk(parent: str | None, depth: int) -> None:
        for n in by_parent.get(parent, []):
            pad = "  " * depth
            if n.type == "subprocess":
                view = graph.views.get(n.id)
                size = f"{view.metrics.num_nodes} nodes / {view.metrics.num_edges} edges" if view else ""
                lines.append(f"{pad}- **{n.label}** (`{n.id}`, {n.meta.get('num_activities')} activities, view: {size})")
                walk(n.id, depth + 1)
            else:
                lines.append(f"{pad}- {n.label} ({n.frequency})")

    walk(None, 0)
    return "\n".join(lines) + "\n"


def merge_rows(path: Path, new_rows: list[dict], order: list[str]) -> list[dict]:
    """Rows of the existing CSV with the logs of this run replaced, in config order,
    so that `--only bpi2017` does not wipe the other logs' results."""
    old: dict[str, dict] = {}
    if path.exists():
        with path.open(encoding="utf-8") as fh:
            old = {r["log"]: r for r in csv.DictReader(fh)}
    old.update({r["log"]: r for r in new_rows})
    return [old[n] for n in order if n in old] + [r for n, r in old.items() if n not in order]


def write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=columns)
        w.writeheader()
        w.writerows(rows)


def plot_view_sizes(rows: list[dict], out: Path) -> None:
    """Grouped bars: nodes a user must read at once, flat DFG vs. worst view after decomposition."""
    plt = setup_matplotlib()
    import numpy as np

    names = [r["log"] for r in rows]
    flat = [r["flat_nodes"] for r in rows]
    after = [r["max_nodes_per_view"] for r in rows]
    x = np.arange(len(names))
    w = 0.38
    fig, ax = plt.subplots(figsize=(7.5, 3.6))
    b1 = ax.bar(x - w / 2 - 0.01, flat, w, color=SERIES_COLORS[0], label="Flat DFG (all activities)")
    b2 = ax.bar(x + w / 2 + 0.01, after, w, color=SERIES_COLORS[1], label="Decomposed (largest single view)")
    ax.bar_label(b1, padding=2, fontsize=8, color=TEXT_SECONDARY)
    ax.bar_label(b2, padding=2, fontsize=8, color=TEXT_SECONDARY)
    ax.set_xticks(x, names, rotation=20, ha="right")
    ax.set_ylabel("Nodes visible at once")
    ax.set_title("Readability: nodes per view before vs. after decomposition")
    ax.grid(axis="x", visible=False)
    ax.legend(loc="upper left")
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out)
    plt.close(fig)


def screenshots(spec: LogSpec, out_dir: Path) -> str:
    """Run the UI smoke test (flat, top level, one expanded subprocess, ...)."""
    try:
        urllib.request.urlopen("http://localhost:8000/health", timeout=3)
        urllib.request.urlopen("http://localhost:5173", timeout=3)
    except OSError:
        return "skipped (start the backend on :8000 and `npm run dev` on :5173)"
    cmd = [
        "node", "scripts/ui-smoke.mjs", str(spec.path), str(out_dir),
        f"--activity-filter={spec.activity_threshold}", f"--edge-filter={spec.edge_threshold}",
    ]
    if spec.llm_naming:
        cmd.append("--llm")
    res = subprocess.run(cmd, cwd=ROOT / "frontend", capture_output=True, text=True, env={**__import__("os").environ, "UI_TIMEOUT_MS": "600000"})
    return "ok" if res.returncode == 0 else f"failed: {(res.stdout + res.stderr).strip().splitlines()[-1:]}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", type=Path, default=ROOT / "experiments" / "config.toml")
    ap.add_argument("--only", nargs="*", help="log names to run (default: all)")
    ap.add_argument("--screenshots", action="store_true", help="also take UI screenshots")
    ap.add_argument("--results-dir", type=Path, default=RESULTS, help="output folder (default: experiments/results)")
    args = ap.parse_args()
    out = args.results_dir.resolve()

    specs = [s for s in load_config(args.config) if not args.only or s.name in args.only]
    namer = None
    if any(s.llm_naming for s in specs):
        from app.llm import build_naming_service

        namer = build_naming_service()

    metric_rows, runtime_rows, md = [], [], ["# Hierarchies found per log", "", "Generated by `experiments/run_all.py` (default parameters).", ""]
    for spec in specs:
        if not spec.path.exists():
            print(f"[skip] {spec.name}: {spec.path.relative_to(ROOT)} not found (see data/README.md)")
            continue
        print(f"[run ] {spec.name} ...", flush=True)
        t0 = time.perf_counter()
        data, t_import = import_log(spec)
        flat, graph, timings = decompose(spec, data, namer)
        timings = {"import": t_import, **timings}
        total = time.perf_counter() - t0

        row = metric_row(spec, flat, graph)
        metric_rows.append(row)
        runtime_rows.append(
            {"log": spec.name, "events": row["events"], **{f"{k}_s": round(timings.get(k, 0.0), 3) for k in STAGES}, "total_s": round(total, 2)}
        )
        (out / "graphs").mkdir(parents=True, exist_ok=True)
        (out / "graphs" / f"{spec.name}.json").write_text(graph.model_dump_json(indent=1), encoding="utf-8")
        md.append(hierarchy_markdown(spec, graph))

        slow = [f"{k}={v:.1f}s" for k, v in timings.items() if v > SLOW_SECONDS]
        print(
            f"       {row['events']} events, {row['activities']} activities -> top {row['top_nodes']} nodes, "
            f"max {row['max_nodes_per_view']}/view, depth {row['hierarchy_depth']}, Q={row['modularity']}  "
            f"[{total:.1f}s{'; SLOW: ' + ', '.join(slow) if slow else ''}]",
            flush=True,
        )
        if args.screenshots:
            print(f"       screenshots: {screenshots(spec, out / 'screenshots' / spec.name)}", flush=True)

    if not metric_rows:
        print("No logs found.")
        return 1
    order = [s.name for s in load_config(args.config)]
    metric_rows = merge_rows(out / "metrics.csv", metric_rows, order)
    runtime_rows = merge_rows(out / "runtime.csv", runtime_rows, order)
    write_csv(out / "metrics.csv", metric_rows, METRIC_COLUMNS)
    write_csv(out / "runtime.csv", runtime_rows, ["log", "events", *[f"{k}_s" for k in STAGES], "total_s"])
    # hierarchies: one file per log, then concatenated in config order
    (out / "hierarchies").mkdir(parents=True, exist_ok=True)
    for block in md[4:]:
        name = block.split("\n", 1)[0].removeprefix("## ").strip()
        (out / "hierarchies" / f"{name}.md").write_text(block, encoding="utf-8")
    parts = [(out / "hierarchies" / f"{n}.md") for n in order]
    (out / "hierarchies.md").write_text(
        "\n".join(md[:4] + [p.read_text(encoding="utf-8") for p in parts if p.exists()]), encoding="utf-8"
    )
    for r in metric_rows:  # values read back from CSV are strings
        for k in ("flat_nodes", "max_nodes_per_view"):
            r[k] = int(float(r[k]))
    plot_view_sizes(metric_rows, out / "plots" / "before_after_view_size.png")
    print(f"Wrote {out.relative_to(ROOT)}/metrics.csv, runtime.csv, graphs/, hierarchies.md, plots/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
