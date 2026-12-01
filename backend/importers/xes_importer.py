"""XES event-log importer (via pm4py)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pm4py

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


class XesImporter(Importer):
    format_name = "xes"
    extensions = (".xes", ".xes.gz")

    def load(self, path: Path, options: ImportOptions) -> ImportResult:
        try:
            df = pm4py.read_xes(str(path), return_legacy_log_object=False)
        except Exception as exc:
            raise LogImportError(f"Cannot read XES: {exc}") from exc

        # XES already uses the standard keys; allow overriding the activity classifier.
        if options.activity_column and options.activity_column != ACTIVITY_COL:
            if options.activity_column not in df.columns:
                raise LogImportError(f"Attribute '{options.activity_column}' not found in XES events.")
            df = df.drop(columns=[ACTIVITY_COL]).rename(columns={options.activity_column: ACTIVITY_COL})
        missing = [c for c in (CASE_COL, ACTIVITY_COL, TIMESTAMP_COL) if c not in df.columns]
        if missing:
            raise LogImportError(f"XES log lacks required attributes: {missing}")
        df[TIMESTAMP_COL] = pd.to_datetime(df[TIMESTAMP_COL], utc=True, errors="coerce")

        warnings: list[str] = []
        log = normalize_log(df, options.lifecycle, warnings)
        return ImportResult(
            source_format=self.format_name,
            log=log,
            columns=ColumnMapping(case_id=CASE_COL, activity=options.activity_column or ACTIVITY_COL, timestamp=TIMESTAMP_COL),
            warnings=warnings,
        )
