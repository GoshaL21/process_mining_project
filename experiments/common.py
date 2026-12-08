"""Shared helpers for the experiment scripts (config, imports, plotting style)."""

from __future__ import annotations

import sys
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
RESULTS = ROOT / "experiments" / "results"
sys.path.insert(0, str(BACKEND))  # use the backend packages without installing them

SLOW_SECONDS = 30.0

# Colors: first three slots of the validated categorical palette (all-pairs safe),
# always combined with distinct markers so identity never depends on color alone.
SERIES_COLORS = ["#257de0", "#f47230", "#00b894"]
SERIES_MARKERS = ["o", "s", "^"]
TEXT_PRIMARY, TEXT_SECONDARY, GRID = "#191919", "#666666", "#e6e6e6"


@dataclass
class LogSpec:
    name: str
    path: Path
    size: str
    activity_threshold: float
    edge_threshold: float
    lifecycle: str | None
    llm_naming: bool


def load_config(path: Path) -> list[LogSpec]:
    cfg = tomllib.loads(path.read_text(encoding="utf-8"))
    d: dict[str, Any] = cfg.get("defaults", {})
    out = []
    for item in cfg.get("log", []):
        merged = {**d, **item}
        out.append(
            LogSpec(
                name=merged["name"],
                path=ROOT / merged["path"],
                size=merged.get("size", ""),
                activity_threshold=float(merged.get("activity_threshold", 0.0)),
                edge_threshold=float(merged.get("edge_threshold", 0.0)),
                lifecycle=merged.get("lifecycle") or None,
                llm_naming=bool(merged.get("llm_naming", False)),
            )
        )
    return out


def import_log(spec: LogSpec):
    """Load a log with the backend importers; returns (ImportResult, seconds)."""
    from importers import ImportOptions, load_file

    start = time.perf_counter()
    data = load_file(spec.path, spec.path.name, ImportOptions(lifecycle=spec.lifecycle))
    return data, time.perf_counter() - start


def setup_matplotlib():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update(
        {
            "figure.dpi": 150,
            "savefig.dpi": 200,
            "savefig.bbox": "tight",
            "font.size": 10,
            "axes.edgecolor": "#b3b3b3",
            "axes.labelcolor": TEXT_PRIMARY,
            "axes.titlesize": 11,
            "axes.titleweight": "bold",
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.grid": True,
            "grid.color": GRID,
            "grid.linewidth": 0.8,
            "xtick.color": TEXT_SECONDARY,
            "ytick.color": TEXT_SECONDARY,
            "legend.frameon": False,
            "lines.linewidth": 2,
            "lines.markersize": 7,
        }
    )
    return plt
