"""FastAPI application: upload logs, build (decomposed) process graphs, read metrics.

Run from ``backend/``:  ``uvicorn app.main:app --reload``
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from app.llm import NamingService, build_naming_service
from app.schemas import (
    DatasetInfo,
    DecomposeParams,
    MetricsResponse,
    ProcessGraph,
    UploadResponse,
)
from app.store import store
from decomposition import run_pipeline
from importers import (
    ColumnMappingError,
    ImportOptions,
    LogCache,
    LogImportError,
    default_cache,
    get_importer,
    load_with_cache,
    supported_extensions,
)

app = FastAPI(title="Process Model Decomposition API", version="0.1.0")

# Built once from backend/.env; tests replace it with a fake provider.
naming_service: NamingService = build_naming_service()
# Parsed-log cache (Parquet): re-uploading the same file skips the slow XES parsing.
log_cache: LogCache | None = default_cache()

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, object]:
    return {
        "status": "ok",
        "supported_extensions": supported_extensions(),
        "llm": {"configured": naming_service.available, "model": naming_service.model},
    }


@app.post("/upload", response_model=UploadResponse)
def upload(
    file: UploadFile = File(...),
    case_column: str | None = Form(None),
    activity_column: str | None = Form(None),
    timestamp_column: str | None = Form(None),
    lifecycle: str | None = Form("complete"),
) -> UploadResponse:
    """Upload an event log (CSV / XES). Columns are auto-detected unless given.

    If the columns of a CSV cannot be used, the 422 ``detail`` is a
    ``ColumnRequest``: ask the user and upload again with ``*_column`` set.
    """
    filename = file.filename or "upload"
    try:
        importer = get_importer(filename)
    except LogImportError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    options = ImportOptions(
        case_column=case_column or None,
        activity_column=activity_column or None,
        timestamp_column=timestamp_column or None,
        lifecycle=lifecycle or None,
    )
    # Stream to a temp file (large logs), keep the original suffix for pm4py.
    suffix = ".xes.gz" if filename.lower().endswith(".xes.gz") else Path(filename).suffix
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        shutil.copyfileobj(file.file, tmp)
        tmp_path = Path(tmp.name)
    try:
        data, _hit = load_with_cache(importer, tmp_path, options, log_cache)
    except ColumnMappingError as exc:
        raise HTTPException(status_code=422, detail=exc.request.model_dump()) from exc
    except LogImportError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        tmp_path.unlink(missing_ok=True)

    ds = store.add(filename, data)
    return UploadResponse(
        dataset_id=ds.dataset_id,
        filename=filename,
        source_format=data.source_format,
        columns=data.columns,
        preview=data.preview,
        summary=data.summary,
        warnings=data.warnings,
    )


@app.get("/datasets", response_model=list[DatasetInfo])
def list_datasets() -> list[DatasetInfo]:
    return [ds.info() for ds in store.all()]


def _get_dataset(dataset_id: str):
    ds = store.get(dataset_id)
    if ds is None:
        raise HTTPException(status_code=404, detail=f"Unknown dataset '{dataset_id}'. Upload it first.")
    return ds


@app.post("/decompose", response_model=ProcessGraph)
def decompose(params: DecomposeParams) -> ProcessGraph:
    """Build the process graph for a dataset. Currently returns the flat DFG."""
    ds = _get_dataset(params.dataset_id)
    graph = run_pipeline(ds.data, params, namer=naming_service)
    ds.last_graph = graph
    return graph


@app.get("/metrics/{dataset_id}", response_model=MetricsResponse)
def metrics(dataset_id: str) -> MetricsResponse:
    """Before/after metrics: flat DFG (same filters as the last run) vs. last decomposition."""
    ds = _get_dataset(dataset_id)
    last = ds.last_graph
    flat_params = (
        last.params.model_copy(update={"mode": "flat"})
        if last and last.params
        else DecomposeParams(dataset_id=dataset_id, mode="flat")
    )
    flat = run_pipeline(ds.data, flat_params)
    decomposed = last.metrics if last is not None and last.view == "decomposed" else None
    return MetricsResponse(dataset_id=dataset_id, flat=flat.metrics, decomposed=decomposed)
