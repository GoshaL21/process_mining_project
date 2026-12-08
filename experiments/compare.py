"""Before/after comparison of two experiment runs (default: baseline vs. v2).

The baseline was produced before the metrics `crossing_frequency_share` and
`avg_clicks_to_activity` existed, so they are recomputed from its saved graphs
(`<base>/graphs/<log>.json`) with the same functions the pipeline now uses.

Outputs (in the new run's folder):
  comparison.csv   log, metric, baseline, new
  comparison.md    one markdown table per log (pasted into RESULTS.md)

Usage: backend/.venv/bin/python -I experiments/compare.py [--base DIR] [--new DIR]
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # run with python -I: add this folder explicitly

from common import RESULTS, ROOT  # noqa: E402

from app.schemas import ProcessGraph  # noqa: E402
from metrics.graph_metrics import avg_clicks_to_activity, crossing_stats  # noqa: E402

# For a new-run log without a baseline row of its own, compare with this one.
BASELINE_OF = {"bpi2019_nofilter": "bpi2019"}

# (label, metrics.csv column or special key, format)
ROWS: list[tuple[str, str, str]] = [
    ("Activities", "activities", "int"),
    ("Top-level nodes / edges", "top", "pair"),
    ("Max nodes / edges per view", "maxview", "pair"),
    ("Subprocesses", "subprocesses", "int"),
    ("Hierarchy depth", "hierarchy_depth", "int"),
    ("Avg. clicks to an activity", "avg_clicks", "f2"),
    ("Modularity Q", "modularity", "f2"),
    ("Crossing DF edges (share)", "crossing_share", "pct"),
    ("Crossing transitions (weighted share)", "crossing_frequency_share", "pct"),
    ("Runtime, first import (s)", "runtime_cold", "f1"),
    ("Runtime, cached import (s)", "runtime_warm", "f1"),
]


def read_csv(path: Path) -> dict[str, dict[str, str]]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as fh:
        return {r["log"]: r for r in csv.DictReader(fh)}


def baseline_extras(base: Path, log: str) -> dict[str, float | None]:
    """New metrics recomputed from a baseline graph JSON."""
    path = base / "graphs" / f"{log}.json"
    if not path.exists():
        return {}
    g = ProcessGraph.model_validate_json(path.read_text(encoding="utf-8"))
    _, share, freq_share = crossing_stats(g.nodes, g.edges)
    return {"crossing_share": share, "crossing_frequency_share": freq_share, "avg_clicks": avg_clicks_to_activity(g.nodes)}


def values(metrics: dict[str, str], runtime: dict[str, str] | None, cold: dict[str, str] | None, extras: dict | None) -> dict[str, object]:
    v: dict[str, object] = dict(metrics)
    v.update(extras or {})
    v["top"] = (metrics.get("top_nodes"), metrics.get("top_edges"))
    v["maxview"] = (metrics.get("max_nodes_per_view"), metrics.get("max_edges_per_view"))
    v["runtime_warm"] = runtime.get("total_s") if runtime else None
    v["runtime_cold"] = cold.get("total_s") if cold else None
    return v


def fmt(value: object, kind: str) -> str:
    if value in (None, ""):
        return "–"
    if kind == "pair":
        a, b = value  # type: ignore[misc]
        return f"{int(float(a))} / {int(float(b))}"
    x = float(value)  # type: ignore[arg-type]
    return {"int": f"{int(x)}", "f1": f"{x:.1f}", "f2": f"{x:.2f}", "pct": f"{100 * x:.0f} %"}[kind]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", type=Path, default=RESULTS)
    ap.add_argument("--new", type=Path, default=RESULTS / "v2")
    args = ap.parse_args()
    base, new = args.base.resolve(), args.new.resolve()

    base_m, base_rt = read_csv(base / "metrics.csv"), read_csv(base / "runtime.csv")
    new_m, new_rt, new_cold = read_csv(new / "metrics.csv"), read_csv(new / "runtime.csv"), read_csv(new / "runtime_cold.csv")

    rows, md = [], []
    for log, nm in new_m.items():
        ref = BASELINE_OF.get(log, log)
        bm = base_m.get(ref)
        # the baseline ran without a parsed-log cache: its runtime is a first import
        b = values(bm, None, base_rt.get(ref), baseline_extras(base, ref)) if bm else {}
        n = values(nm, new_rt.get(log), new_cold.get(log), None)
        title = f"#### {log}" + (f" (baseline: {ref})" if ref != log else "")
        md += [title, "", "| Metric | Baseline | v2 |", "|---|---:|---:|"]
        for label, key, kind in ROWS:
            bv, nv = fmt(b.get(key), kind), fmt(n.get(key), kind)
            if key == "runtime_warm":
                bv = "–"  # no cache in the baseline
            md.append(f"| {label} | {bv} | {nv} |")
            rows.append({"log": log, "metric": label, "baseline": bv, "new": nv})
        md.append("")

    with (new / "comparison.csv").open("w", newline="", encoding="utf-8") as fh:
        wr = csv.DictWriter(fh, fieldnames=["log", "metric", "baseline", "new"])
        wr.writeheader()
        wr.writerows(rows)
    (new / "comparison.md").write_text("\n".join(md), encoding="utf-8")
    print(f"Wrote {(new / 'comparison.md').relative_to(ROOT)} and comparison.csv ({len(new_m)} logs)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
