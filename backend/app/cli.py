"""Development server for the process decomposition API."""

import sys
from pathlib import Path

import uvicorn


def main() -> None:
    """Run Uvicorn with auto-reload and forward any extra CLI options."""
    backend = str(Path(__file__).resolve().parents[1])
    uvicorn.main(
        ["app.main:app", "--app-dir", backend, "--reload", "--reload-dir", backend, *sys.argv[1:]],
        prog_name="uv run backend",
    )
