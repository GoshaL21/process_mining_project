# Automated Decomposition of Process Models

This app breaks a large Directly-Follows Graph (DFG) into a hierarchy of smaller
subprocesses. You can expand a subprocess to see its details or collapse it to
see the high-level view.
Process Mining course project, MSc AI & Data Analysis, AGH Kraków.

> **Status (step 3):** end-to-end. Upload a CSV or XES log, tune the
> parameters, and explore the decomposition in the web UI (expand/collapse,
> level-by-level drill-down, before/after metrics), with optional LLM naming
> of subprocesses. [docs/SOURCES.md](docs/SOURCES.md) lists what we
> borrowed from the literature and what we added.

## Repository layout

```
backend/
  app/            FastAPI app (main.py), JSON contract (schemas.py), dataset store
  importers/      file -> ImportResult; one class per format (csv, xes; bpmn later)
  decomposition/  pipeline.py: dfg.py (step 1), weights.py (2), clustering.py (3), abstraction.py (4)
  metrics/        graph metrics for before/after comparison
  app/llm/        optional LLM naming: provider interface, Anthropic and OpenRouter clients, cache
    prompts/naming_v1.txt  the naming prompt (versioned; quoted in the report)
  tests/          pytest suite (runs on data/samples/repairExample.csv)
frontend/         React + Vite + TypeScript + Cytoscape.js (ELK layout) UI
  src/types/graph.ts   TypeScript mirror of backend/app/schemas.py
  src/graph/visible.ts what is drawn for a given expand/collapse state (unit-tested)
  src/graph/order.ts   left-to-right order of the nodes; style.ts: colours and ELK layout
  src/components/      GraphView (Cytoscape), LogPanel, ColumnDialog, ParamsPanel, SidePanel
  scripts/ui-smoke.mjs headless UI check and screenshots
data/samples/     small sample logs (public logs go in data/logs/, gitignored; see data/README.md)
experiments/      batch scripts, results and plots for the report (see experiments/README.md, RESULTS.md)
compose.yaml      runs backend + frontend in Docker (backend/Dockerfile, frontend/Dockerfile, frontend/nginx.conf)
```

## Run with Docker

The quickest way to run the app. It needs only Docker with the Compose plugin.

```bash
docker compose up --build           # UI: http://localhost:8080, API: http://localhost:8000 (docs at /docs)
```

`Ctrl+C` stops it. `docker compose down` removes the containers; add `-v` to
also delete the caches.

- **Two containers:** `backend` (uvicorn) and `frontend` (nginx). nginx serves
  the built UI and forwards `/api/*` to the backend, so the browser talks to
  one origin.
- **Ports** are published on localhost only, because the API has no
  authentication. If a port is taken: `WEB_PORT=3000 API_PORT=8001 docker compose up`.
- **LLM naming:** if `backend/.env` exists, it is passed to the backend
  container (see [LLM naming](#llm-naming-optional)). After changing it, run
  `docker compose up -d` again.
- **Caches** (parsed logs, LLM names) are stored in the `backend-cache` volume
  and survive restarts. Uploaded datasets are kept in memory and do not.
- **After a code change**, run `docker compose up --build` again. There is no
  hot reload; for development use the manual setup below.
- `npm run ui:smoke` needs the Vite dev server (`npm run dev`), not the UI
  container: it uses a hook that exists only in dev builds. The dev server
  works with the backend container on port 8000.

## Requirements

For running without Docker:

- Python 3.11+
- Node.js 20+
- Google Chrome (only for the optional `npm run ui:smoke` check)

## Backend

```bash
cd backend
python3.11 -m venv .venv            # or: uv venv --python 3.11 .venv
source .venv/bin/activate
pip install -r requirements.txt     # or: uv pip install -r requirements.txt
uvicorn app.main:app --reload       # http://localhost:8000, docs at /docs
pytest                              # run the tests
```

Try it without the UI:

```bash
ID=$(curl -s -F "file=@../data/samples/repairExample.csv" localhost:8000/upload | python -c "import sys,json;print(json.load(sys.stdin)['dataset_id'])")
curl -s -X POST localhost:8000/decompose -H 'content-type: application/json' -d "{\"dataset_id\":\"$ID\",\"mode\":\"flat\"}"
curl -s localhost:8000/metrics/$ID
```

## Frontend

```bash
cd frontend
npm install
npm run dev                         # http://localhost:5173
```

The UI calls `http://localhost:8000` by default. To use a different backend,
copy `.env.example` to `.env` and set `VITE_API_URL`.

```bash
npm test                            # unit tests (vitest)
npm run build                       # typecheck + production build
npm run ui:smoke                    # needs backend + dev server running; writes screenshots/
npm run ui:smoke -- ../data/samples/running-example.xes screenshots --llm   # with "LLM names" on
```

### Using the UI

1. **Event log:** choose a `.csv` or `.xes` file, or drop it on the graph area. It is uploaded and decomposed with the current parameters. If a CSV has columns that are not recognised, a dialog shows the first rows and asks which columns hold the case ID, activity and timestamp. **Change columns** opens the same dialog later, for example to use the start date instead of the end date.
2. **Parameters:** edge weights, max activities per view (N), max depth, an extra resolution for the grid search, algorithm, and the activity and edge filters. Press **Apply** to recompute.
3. **Views** (tabs above the graph). Every graph runs from left (start) to right (end). A graph that is too wide to read opens at its start; the button in the bottom-right corner shows all of it.
   - **Before: flat DFG**: the plain directly-follows graph. If it has more than 200 edges and no edge filter is set, only 200 are drawn: the ones that keep every activity connected, then the most frequent ones (BPI 2019: 200 of 538 edges, 99.6% of all transitions). A notice says so and offers **Show all edges**.
   - **After: expand / collapse**: starts at the top level. Double-click a subprocess, or use the button in the side panel, to open or close it. **Expand one level**, **Expand all** and **Collapse all** act on the whole graph. Gold edges are aggregated: their frequency is the sum of the leaf edges they stand for.
   - **After: level by level**: one level at a time, showing each subprocess's own DFG built by log projection, with its own start and end. Double-click a subprocess to drill in; the breadcrumb goes back up.
4. **Side panel:** details of the selected node (for a subprocess: inner size, children, and Expand / Open inner process buttons), the before/after metric table, and notes. Selecting a node also dims everything it is not connected to. The buttons at both ends of the header hide the panels.

## API

| Method | Path | Description |
|---|---|---|
| GET | `/health` | Status and supported file extensions |
| POST | `/upload` | multipart `file` (`.csv`, `.xes`, `.xes.gz`); optional form fields `case_column`, `activity_column`, `timestamp_column`, `lifecycle` (default `complete`; empty = keep all). Returns `dataset_id`, the columns used, the first rows (CSV) and the log summary. If the columns of a CSV cannot be used, it answers 422 with a `ColumnRequest` (see below) |
| GET | `/datasets` | Uploaded datasets |
| POST | `/decompose` | JSON `DecomposeParams` → `ProcessGraph` |
| GET | `/metrics/{dataset_id}` | Flat vs. last decomposed metrics |

### CSV column detection

Column names are matched case-insensitively:

- **Case:** `case:concept:name`, `Case ID`, `case_id`, `case`
- **Activity:** `concept:name`, `Activity`, `activity_name`, `event`, `task`
- **Timestamp:** `time:timestamp`, `Complete Timestamp`, `End Timestamp`, `timestamp`, …, `Start Timestamp`

If a column is not detected, `/upload` answers 422 and `detail` says what is
needed. The UI turns this into the column dialog; other clients send the file
again with `case_column`, `activity_column` and `timestamp_column`.

```jsonc
{
  "code": "columns_required",
  "message": "Could not detect the timestamp column.",
  "roles": ["timestamp"],               // what needs attention
  "suggested": { "case_id": "Case ID", "activity": "Activity", "timestamp": "End Date" },
  "preview": { "columns": ["Case ID", "Activity", "Start Date", "End Date"], "rows": [["Case 1", "..."]] }
}
```

`suggested` can contain a guess from a looser match ("End Date"). It is only
offered, never used without asking, because a wrong column would silently give
a wrong graph. The same answer is sent if a column does not exist, is used
twice, or does not contain dates.

Dates such as `9.3.10` are ambiguous, so the order of day and month is decided
once for the whole column: day first if any first number is above 12, month
first if any second number is, otherwise day first for dates with dots and
month first for the rest.

Events are sorted by case and timestamp. The sort is stable, so events with
the same timestamp keep their order from the file.

## JSON contract (`ProcessGraph`)

```jsonc
{
  "dataset_id": "0b1cf9b3b4d5",
  "view": "flat",                       // "flat" | "decomposed"
  "nodes": [{ "id": "act::Register", "label": "Register", "type": "activity",
              "parent": null, "frequency": 1104, "depth": 0, "meta": {} }],
  "edges": [{ "id": "act::Register->act::Analyze Defect", "source": "act::Register",
              "target": "act::Analyze Defect", "frequency": 1104, "kind": "flow", "weight": null }],
  "hierarchy": { "roots": ["sp::1", "sp::2"], "children": { "sp::1": ["act::Register", "..."] } },
  "views": {                            // one small DFG per hierarchy level
    "root":  { "id": "root", "label": "Top level", "node_ids": ["__start__", "sp::1", "sp::2", "__end__"],
               "edges": [{ "source": "sp::2", "target": "sp::1", "frequency": 1104, "kind": "aggregated", ... }],
               "metrics": { "num_nodes": 2, "num_edges": 1, "density": 0.25 } },
    "sp::1": { ... }                    // inner DFG of a subprocess (log projection)
  },
  "metrics": { "num_nodes": 10, "num_edges": 25, "density": 0.2778, ... },
  "log_summary": { "num_cases": 1104, "num_events": 7733, "num_activities": 8, "num_variants": 62 },
  "params": { ... },
  "warnings": []
}
```

- Node types: `activity | subprocess | start | end | gateway`.
- Start and end nodes have the ids `__start__` and `__end__`.
- `Node.parent` is the source of truth for the hierarchy; `hierarchy` is a derived index.
- Edge kinds: `flow` is a real directly-follows edge between leaf nodes (`edges`); `aggregated` is an edge inside a view (`views[...].edges`), between that view's direct children.
- `metrics.num_nodes`, `num_edges` and `density` describe the leaf DFG, so they are the same before and after. The decomposition shows up in `top_level_*`, `max_*_per_view`, `modularity`, `crossing_edges`, `crossing_share` (share of DF edges between different parents), `crossing_frequency_share` (the same, weighted by frequency: share of transitions) and `avg_clicks_to_activity` (mean number of subprocesses to expand before an activity is visible; 0 when flat).

## Decomposition parameters (`POST /decompose`)

| Field | Default | Meaning |
|---|---|---|
| `mode` | `decomposed` | `flat` = plain DFG (the "before" view) |
| `weights` | `{directly_follows: .8, co_occurrence: .2, name_similarity: 0}` | Coefficients of the combined activity similarity |
| `max_cluster_size` | 7 | N. The top level is split while it has more than N activities; a subprocess only when it has more than N + 2 (smaller ones are shown as one view) |
| `max_depth` | 3 | Maximum nesting of subprocesses |
| `algorithm` | `leiden` | or `louvain` |
| `resolution` | 1.0 | Extra point on the resolution grid (13 log-spaced values, 1/16..16) that is searched for the best 2..N split |
| `selection` | `{modularity: 1, crossing: .5, more_clusters: .05}` | Weights of the split score (see docs/SOURCES.md) |
| `activity_threshold` | 0 | Drop activities below this fraction of the most frequent one |
| `edge_threshold` | 0 | Drop edges below this fraction of the most frequent one, except those needed to keep every activity on a path from start to end. `warnings` says how many were kept for that reason |
| `random_seed` | 42 | Makes clustering reproducible |

### Adding a new input format

1. Subclass `importers.base.Importer`.
2. Fill `ImportResult.log` (event logs) or `ImportResult.graph` (models such as BPMN).
3. Register it in `importers/__init__.py`.
4. Bump the importer's `version` whenever its output changes, so cached logs are re-parsed.

Nothing else needs to change.

## LLM naming (optional)

Subprocesses get a deterministic name by default (most frequent activity, e.g.
"Test Repair +5"). With **LLM names** switched on in the UI (or
`"llm_naming": true` in `/decompose`), an LLM proposes a 2–4 word name and a
one-sentence description for each subprocess.

```bash
cp backend/.env.example backend/.env   # then set ANTHROPIC_API_KEY or OPENROUTER_API_KEY
```

| Key in `backend/.env` | Requests go to | Default `LLM_MODEL` |
|---|---|---|
| `ANTHROPIC_API_KEY` | Anthropic's API directly | `claude-opus-5-6` |
| `OPENROUTER_API_KEY` | OpenRouter, or any OpenAI-compatible API (`LLM_BASE_URL`) | `openai/gpt-4.1-mini` |

With both keys set, OpenRouter is used unless `LLM_PROVIDER=anthropic`. The file is
read at startup: restart the backend after a change (Docker: `docker compose up -d`
recreates it). Uploaded logs are lost on a restart. The activity names of the log are
sent to the chosen provider, and only when **LLM names** is on.

- **Naming only.** The LLM receives the clusters *after* clustering and only
  renames them; nodes, edges, hierarchy and metrics are identical with and without it.
- **Input per cluster:** activities (most frequent first), its 5 most frequent
  inner transitions, the parent and sibling subprocesses (provisional names).
- **Output:** strict JSON `{"clusters": [{"id", "name", "short_description"}]}`
  (OpenRouter: JSON mode, temperature 0; Claude: enforced with a JSON schema, as
  current Claude models have no temperature setting). The prompt asks for 2–4 words;
  the validator accepts 1–5 words and ≤ 60 characters, anything else falls back
  for that cluster.
- **Few requests:** all clusters go into one request (`LLM_BATCH_SIZE`, default 25 per request).
- **Cache:** `backend/.cache/llm_names.json`, keyed by the cluster's activity set
  + model + prompt version. A second run makes no requests and works offline.
  Delete the file to re-ask the LLM. The cache is gitignored. (In Docker it is
  in the `backend-cache` volume: `docker compose down -v` deletes it, together
  with the parsed-log cache.)
- **Never fails:** without a key, on a timeout, an HTTP error, a refusal or an
  invalid reply, the affected subprocesses keep their fallback names and a note
  appears under *Notes*.
- **In the UI:** LLM names carry a ✦ marker; the side panel shows the
  description, the name without the LLM and the full activity list.
- **Prompt file:** [backend/app/llm/prompts/naming_v1.txt](backend/app/llm/prompts/naming_v1.txt) (system part + user template, quoted as-is in the report).
  To change it, add `naming_v2.txt` and bump `PROMPT_VERSION` in `app/llm/naming.py`
  (this also invalidates the cache).

`GET /health` reports whether a key is configured and which model is used.
The tests use fake providers and block real network access, so `pytest` never calls an API.

## Known limitations (so far)

- Uploaded datasets are kept in memory and are lost when the server restarts.
- Only one lifecycle transition is kept (`complete` by default).
- Activity filtering uses log projection: the events of removed activities are dropped and their neighbours are linked directly.
- The inner view of a subprocess uses log projection (FlexHMiner), which keeps one projected trace per case. Its start count is therefore the number of cases that enter the subprocess, which can be lower than the number of transitions into it on the parent level. Projection can also create edges between activities that are not directly connected in the full log (an activity from another subprocess sat between them).
- Co-occurrence (Jaccard over cases) is close to 1 for activities that appear in almost every case, so a high co-occurrence weight can merge phases that a DF-only clustering separates. On repairExample, modularity is 0.01 with 0.5/0.5 weights and 0.21 with DF only.
- Name similarity is lexical (shared words), not embeddings yet.
- LLM names depend on the model and are cached per activity set: changing the parameters so that a cluster gains or loses one activity triggers a new request for that cluster. The parent/sibling context is not part of the cache key, so a cached name can be reused in a different context.
- In the expand/collapse view, edge frequencies between subprocesses are sums of leaf DFG edges. The level-by-level view uses log projection, so a subprocess's inner view can show different numbers (see above).
- On dense graphs, the frequency labels of edges that run close together can overlap.
- If no resolution yields ≤ N clusters, a view can still have more than N children. Each such case is reported in `warnings`.
- Hierarchy cleanup: a subprocess view can hold up to N + 2 activities (it is not split again). A subprocess whose view would have exactly one child subprocess, or at most 2 nodes, is flattened into its parent, unless that would push the parent above N nodes. Flattened activities count as single-activity communities in the top-level modularity, which lowers Q (repairExample: 0.21 → 0.07 with the same clusters).
- The best split is chosen among the 14 grid resolutions only. A narrow band of resolutions between two grid points can be missed.
- Large logs: the first import of a large XES is slow (BPI 2017 takes 37 s, BPI 2019 takes 58 s and about 4.7 GB RAM); later imports come from the Parquet cache. The layout runs in the browser's main thread: BPI 2019 with all 538 edges blocks the page for about 3 s in the flat view and 4 to 6 s with everything expanded.
