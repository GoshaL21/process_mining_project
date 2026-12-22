"""Importer interface.

An importer turns an uploaded file into an ``ImportResult``. Log importers
(CSV, XES) fill ``log`` with a normalised event table; model importers
(e.g. a future ``bpmn_importer.py``) fill ``graph`` directly. Everything
downstream (DFG building, decomposition, UI) only depends on ``ImportResult``
and ``ProcessGraph``, so new formats plug in without touching other code.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from app.schemas import ColumnMapping, ColumnPreview, ColumnRequest, LogSummary, ProcessGraph

# Normalised column names (pm4py's standard XES keys).
CASE_COL = "case:concept:name"
ACTIVITY_COL = "concept:name"
TIMESTAMP_COL = "time:timestamp"
LIFECYCLE_COL = "lifecycle:transition"


class LogImportError(ValueError):
    """Raised when a file cannot be interpreted as an event log / model."""


class ColumnMappingError(LogImportError):
    """The user has to choose the case / activity / timestamp columns.
    ``request`` carries what they need for that: header, sample rows, best guess."""

    def __init__(self, request: ColumnRequest) -> None:
        super().__init__(f"{request.message} Available columns: {request.preview.columns}")
        self.request = request


@dataclass
class ImportOptions:
    """User-supplied hints; ``None`` means auto-detect."""

    case_column: str | None = None
    activity_column: str | None = None
    timestamp_column: str | None = None
    lifecycle: str | None = "complete"  # keep only this lifecycle transition; None = keep all


@dataclass
class ImportResult:
    source_format: str
    log: pd.DataFrame | None = None  # columns CASE_COL, ACTIVITY_COL, TIMESTAMP_COL (+ extras)
    graph: ProcessGraph | None = None  # for model-only formats (BPMN)
    columns: ColumnMapping | None = None
    preview: ColumnPreview | None = None  # header + first rows (CSV only)
    warnings: list[str] = field(default_factory=list)

    @property
    def summary(self) -> LogSummary | None:
        return summarize_log(self.log) if self.log is not None else None


class Importer(ABC):
    """Base class: declare supported extensions and implement ``load``."""

    format_name: str = "unknown"
    extensions: tuple[str, ...] = ()
    # Bump when the parsed output changes (e.g. new normalisation rules):
    # it is part of the parsed-log cache key (importers/cache.py).
    version: str = "1"

    def can_handle(self, filename: str) -> bool:
        name = filename.lower()
        return any(name.endswith(ext) for ext in self.extensions)

    @abstractmethod
    def load(self, path: Path, options: ImportOptions) -> ImportResult:
        """Parse ``path`` and return a normalised ``ImportResult``."""


# --------------------------------------------------------------------------- #
# Shared helpers for log importers
# --------------------------------------------------------------------------- #
def normalize_log(df: pd.DataFrame, lifecycle: str | None, warnings: list[str]) -> pd.DataFrame:
    """Clean a log that already uses the standard column names.

    * optional lifecycle filter (e.g. keep only ``complete`` events),
    * drop rows without case id / activity / timestamp,
    * cast ids and labels to str, sort by case then timestamp (stable, so
      events with equal timestamps keep their file order).
    """
    df = df.copy()
    if lifecycle and LIFECYCLE_COL in df.columns:
        lc = df[LIFECYCLE_COL].astype(str).str.lower()
        if (lc == lifecycle.lower()).any():
            dropped = int((lc != lifecycle.lower()).sum())
            df = df[lc == lifecycle.lower()]
            if dropped:
                warnings.append(f"Kept only '{lifecycle}' lifecycle events ({dropped} other events dropped).")

    before = len(df)
    df = df.dropna(subset=[CASE_COL, ACTIVITY_COL, TIMESTAMP_COL])
    if len(df) < before:
        warnings.append(f"Dropped {before - len(df)} events with missing case id, activity or timestamp.")
    if df.empty:
        raise LogImportError("The log contains no usable events.")

    df[CASE_COL] = df[CASE_COL].astype(str)
    df[ACTIVITY_COL] = df[ACTIVITY_COL].astype(str)
    df = df.reset_index(drop=True)
    df = df.sort_values([CASE_COL, TIMESTAMP_COL], kind="stable").reset_index(drop=True)
    return df


def summarize_log(df: pd.DataFrame) -> LogSummary:
    """Cases, events, distinct activities and distinct variants of a normalised log."""
    variants = df.groupby(CASE_COL, sort=False)[ACTIVITY_COL].agg(tuple)
    return LogSummary(
        num_cases=int(df[CASE_COL].nunique()),
        num_events=int(len(df)),
        num_activities=int(df[ACTIVITY_COL].nunique()),
        num_variants=int(variants.nunique()),
    )
