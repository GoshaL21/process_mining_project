# Experiments

Batch scripts that run the logs listed in `config.toml` through the same
pipeline the API uses (`backend/decomposition/pipeline.py`) and save the
before/after tables and plots for the report. The findings are in
[RESULTS.md](RESULTS.md).

## Setup

```bash
backend/.venv/bin/pip install -r experiments/requirements.txt   # matplotlib
```

Download the public logs as described in [../data/README.md](../data/README.md).
Logs whose file is missing are skipped with a note.

## Scripts

| Command (from the repo root) | What it does |
|---|---|
| `backend/.venv/bin/python -I experiments/run_all.py` | Every log in `config.toml`, default parameters |
| `... run_all.py --only sepsis bpi2012` | Only these logs; rows of other logs in the CSVs are kept |
| `... run_all.py --screenshots` | Also runs `frontend/scripts/ui-smoke.mjs` per log (needs the backend on :8000 and `npm run dev` on :5173) |
| `backend/.venv/bin/python -I experiments/sweep.py` | Parameter sweep on Sepsis, plus a seed-stability check |
| `... --results-dir experiments/results/v2` | (both scripts) write to another folder, e.g. to keep a baseline |
| `backend/.venv/bin/python -I experiments/compare.py` | Before/after tables: `results/` (baseline) vs. `results/v2/` → `v2/comparison.md`, `v2/comparison.csv` |

`-I` (isolated mode) is optional. It keeps Python from importing anything from
the current folder, which is a sensible default when reading downloaded files.

`config.toml` lists, for each log, the path, the activity and edge filter
thresholds, and the lifecycle transition to keep. `[defaults]` applies to every
log unless the log overrides it.

## Outputs (`experiments/results/`; `results/v2/` holds the run after the fixes of 2026-12-08)

| File | Content |
|---|---|
| `metrics.csv` | Per log: size, flat DFG (nodes, edges, density) vs. decomposed (top-level nodes/edges, max nodes/edges per view, subprocesses, depth, modularity, crossing edges, their share of edges and of transitions, average clicks to reach an activity) |
| `runtime.csv` | Seconds per stage: import, dfg, clustering, abstraction, naming, metrics, total |
| `v2/runtime_cold.csv` | v2 only: the same for a first import (empty parsed-log cache); `runtime.csv` there is with a cached import |
| `v2/comparison.*` | v2 only: baseline vs. v2 per log (from `compare.py`) |
| `graphs/<log>.json` | The full `ProcessGraph` returned by the pipeline (what the UI renders) |
| `hierarchies.md`, `hierarchies/<log>.md` | The activity tree per log, for judging the clusters by hand |
| `plots/before_after_view_size.png` | Largest graph a user has to read: flat DFG vs. largest view after decomposition |
| `sweep_sepsis.csv` | 27 runs: max activities per view (5, 7, 10) × resolution (0.5, 1, 2; baseline: start of the search, v2: extra grid point) × weights DF/co-occurrence (1/0, 0.8/0.2, 0.5/0.5) |
| `seed_stability_sepsis.csv` | Default parameters with 20 random seeds |
| `plots/sweep_*.png` | Sweep plots: modularity, readability, resolution heat map |
| `screenshots/<log>/` | UI screenshots (with `--screenshots`): top level, one subprocess expanded, all expanded, flat DFG, inner process |

Runtimes over 30 s are flagged `SLOW` in the console output.
