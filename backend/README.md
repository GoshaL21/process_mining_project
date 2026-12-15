# Process decomposition API

Run these commands from `backend/`. uv selects Python 3.13 and creates
`backend/.venv`. The existing `requirements.txt` is available for pip users.

```bash
uv sync
uv run backend
```

Open [the API docs](http://localhost:8000/docs) to try the endpoints.
The server reloads when Python files change. Stop it with Ctrl+C.
Run `uv run pytest` to test the backend.

The UI uses npm in `frontend/`. To run a sample experiment with the backend
environment from `backend/` and keep the report results unchanged, use

```bash
uv run python -I ../experiments/run_all.py --only repairExample --results-dir .cache/experiments
```
