"""CSV event-log importer with automatic column detection."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from app.schemas import ColumnMapping
from importers.base import (
    ACTIVITY_COL,
    CASE_COL,
    TIMESTAMP_COL,
    LogImportError,
    ImportOptions,
    Importer,
    ImportResult,
    normalize_log,
)

# Candidate header names (compared case-insensitively), in priority order.
# Covers pm4py/XES-style exports and Disco/Celonis-style exports
# (e.g. "Case ID", "Activity", "Complete Timestamp").
CASE_CANDIDATES = ["case:concept:name", "case id", "case_id", "caseid", "case"]
ACTIVITY_CANDIDATES = ["concept:name", "activity", "activity name", "activity_name", "event", "task"]
TIMESTAMP_CANDIDATES = [
    "time:timestamp",
    "complete timestamp",
    "end timestamp",
    "timestamp",
    "end_time",
    "time",
    "start timestamp",
    "start_time",
]


def _detect(columns: list[str], candidates: list[str], explicit: str | None, role: str) -> str:
    """Return the column to use for ``role``: the explicit choice or the first matching candidate."""
    if explicit:
        if explicit not in columns:
            raise LogImportError(f"Column '{explicit}' (for {role}) not found. Available: {columns}")
        return explicit
    lowered = {c.strip().lower(): c for c in columns}
    for cand in candidates:
        if cand in lowered:
            return lowered[cand]
    raise LogImportError(
        f"Could not detect the {role} column. Available: {columns}. Pass it explicitly when uploading."
    )


class CsvImporter(Importer):
    format_name = "csv"
    extensions = (".csv",)

    def load(self, path: Path, options: ImportOptions) -> ImportResult:
        try:
            # sep=None + python engine sniffs ',' vs ';' vs tab.
            raw = pd.read_csv(path, sep=None, engine="python")
        except Exception as exc:  # pandas raises many different error types
            raise LogImportError(f"Cannot read CSV: {exc}") from exc

        cols = list(raw.columns)
        case_col = _detect(cols, CASE_CANDIDATES, options.case_column, "case id")
        act_col = _detect(cols, ACTIVITY_CANDIDATES, options.activity_column, "activity")
        ts_col = _detect(cols, TIMESTAMP_CANDIDATES, options.timestamp_column, "timestamp")

        warnings: list[str] = []
        # Drop pre-existing standard-named columns that would clash with the rename.
        clashes = [c for c in (CASE_COL, ACTIVITY_COL, TIMESTAMP_COL) if c in cols and c not in (case_col, act_col, ts_col)]
        df = raw.drop(columns=clashes).rename(
            columns={case_col: CASE_COL, act_col: ACTIVITY_COL, ts_col: TIMESTAMP_COL}
        )
        df[TIMESTAMP_COL] = pd.to_datetime(df[TIMESTAMP_COL], format="mixed", errors="coerce", utc=True)
        if df[TIMESTAMP_COL].isna().all():
            raise LogImportError(f"Column '{ts_col}' could not be parsed as timestamps.")

        log = normalize_log(df, options.lifecycle, warnings)
        return ImportResult(
            source_format=self.format_name,
            log=log,
            columns=ColumnMapping(case_id=case_col, activity=act_col, timestamp=ts_col),
            warnings=warnings,
        )
