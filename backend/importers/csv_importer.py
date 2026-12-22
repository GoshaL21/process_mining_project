"""CSV event-log importer with automatic column detection.

Well-known header names are used silently. If a role has no such column, the
importer raises ``ColumnMappingError`` with a best guess, so the user confirms
or corrects the mapping instead of getting a silently wrong process graph.
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from app.schemas import ColumnMapping, ColumnPreview, ColumnRequest, ColumnRole
from importers.base import (
    ACTIVITY_COL,
    CASE_COL,
    TIMESTAMP_COL,
    ColumnMappingError,
    LogImportError,
    ImportOptions,
    Importer,
    ImportResult,
    normalize_log,
)

ROLE_LABELS: dict[ColumnRole, str] = {"case_id": "case ID", "activity": "activity", "timestamp": "timestamp"}

# Candidate header names (compared case-insensitively), in priority order.
# Covers pm4py/XES-style exports and Disco/Celonis-style exports
# (e.g. "Case ID", "Activity", "Complete Timestamp").
CANDIDATES: dict[ColumnRole, list[str]] = {
    "case_id": ["case:concept:name", "case id", "case_id", "caseid", "case"],
    "activity": ["concept:name", "activity", "activity name", "activity_name", "event", "task"],
    "timestamp": [
        "time:timestamp",
        "complete timestamp",
        "end timestamp",
        "timestamp",
        "end_time",
        "time",
        "start timestamp",
        "start_time",
    ],
}

# Looser header patterns, only used to suggest a column to the user.
GUESSES: dict[ColumnRole, list[str]] = {
    "case_id": [r"case|trace", r"(order|ticket|incident|request|claim|application|patient).*(id|no|nr|number|key)", r"\bid\b|_id$"],
    "activity": [r"activity|event", r"task|step|action|operation", r"status|state"],
    "timestamp": [r"(end|complete|finish).*(time|date)|(time|date).*(end|complete|finish)", r"time|date"],
}

# Headers that match a guess but cannot be meant ("event time", "event_id").
NOT_A_GUESS: dict[ColumnRole, str] = {"case_id": r"time|date", "activity": r"time|date|\bid\b|_id$", "timestamp": r"timezone"}

PREVIEW_ROWS = 5


def _detect(columns: list[str], role: ColumnRole) -> str | None:
    """First well-known header name for ``role``."""
    lowered = {c.strip().lower(): c for c in columns}
    return next((lowered[cand] for cand in CANDIDATES[role] if cand in lowered), None)


def _guess(columns: list[str], role: ColumnRole, taken: set[str]) -> str | None:
    """First free column whose header looks like ``role``."""
    for pattern in GUESSES[role]:
        for c in columns:
            name = c.lower()
            if c not in taken and re.search(pattern, name) and not re.search(NOT_A_GUESS[role], name):
                return c
    return None


def _preview(raw: pd.DataFrame) -> ColumnPreview:
    head = raw.head(PREVIEW_ROWS)
    return ColumnPreview(
        columns=list(raw.columns),
        rows=[["" if pd.isna(v) else str(v) for v in row] for row in head.itertuples(index=False, name=None)],
    )


def _column_error(
    raw: pd.DataFrame,
    message: str,
    roles: list[ColumnRole],
    chosen: dict[ColumnRole, str | None],
    rejected: str | None = None,
) -> ColumnMappingError:
    """Error that keeps the columns chosen so far and guesses the missing ones (never ``rejected``)."""
    columns = list(raw.columns)
    suggested = dict(chosen)
    for role in suggested:
        if suggested[role] is None:
            suggested[role] = _guess(columns, role, taken={c for c in (*suggested.values(), rejected) if c})
    return ColumnMappingError(ColumnRequest(message=message, roles=roles, suggested=suggested, preview=_preview(raw)))


def _resolve_columns(raw: pd.DataFrame, options: ImportOptions) -> ColumnMapping:
    """The column of every role: the explicit choice, else a well-known header name."""
    columns = list(raw.columns)
    explicit: dict[ColumnRole, str | None] = {
        "case_id": options.case_column,
        "activity": options.activity_column,
        "timestamp": options.timestamp_column,
    }
    chosen = {role: col if col in columns else None for role, col in explicit.items()}

    unknown = [role for role, col in explicit.items() if col and col not in columns]
    if unknown:
        named = ", ".join(f"'{explicit[r]}' (for {ROLE_LABELS[r]})" for r in unknown)
        raise _column_error(raw, f"Column {named} not found.", unknown, chosen)

    chosen = {role: col or _detect(columns, role) for role, col in chosen.items()}
    missing = [role for role, col in chosen.items() if col is None]
    if missing:
        labels = [ROLE_LABELS[r] for r in missing]
        named = " and ".join([", ".join(labels[:-1]), labels[-1]]) if len(labels) > 1 else labels[0]
        raise _column_error(raw, f"Could not detect the {named} column{'s' if len(labels) > 1 else ''}.", missing, chosen)

    same = [role for role, col in chosen.items() if list(chosen.values()).count(col) > 1]
    if same:
        named = " and ".join(ROLE_LABELS[r] for r in same)
        raise _column_error(raw, f"Column '{chosen[same[0]]}' cannot be used for {named} at the same time.", same, chosen)
    return ColumnMapping(**chosen)


def _is_day_first(values: pd.Series) -> bool:
    """Whether dates such as ``9.3.10`` or ``25/3/2010`` start with the day.

    pandas reads the first number as the month where it can, which mixes up
    both orders within one column ("9.3.10" -> 3 September, "25.3.10" ->
    25 March). So the order is decided once per column: by any number that
    cannot be a month, otherwise by the separator (dotted dates are day-first).
    """
    if not pd.api.types.is_string_dtype(values):
        return False
    parts = values.str.extract(r"^\s*(\d{1,2})([./-])(\d{1,2})\2\d{2,4}\b").dropna()
    if parts.empty:
        return False
    if (parts[0].astype(int) > 12).any():
        return True
    if (parts[2].astype(int) > 12).any():
        return False
    return bool((parts[1] == ".").all())


class CsvImporter(Importer):
    format_name = "csv"
    extensions = (".csv",)
    version = "2"  # day-first dates; preview stored with the log

    def load(self, path: Path, options: ImportOptions) -> ImportResult:
        if path.stat().st_size == 0:
            raise LogImportError("The file is empty.")
        try:
            # sep=None + python engine sniffs ',' vs ';' vs tab.
            raw = pd.read_csv(path, sep=None, engine="python")
        except Exception as exc:  # pandas raises many different error types
            raise LogImportError(f"Cannot read CSV: {exc}") from exc

        mapping = _resolve_columns(raw, options)
        chosen = [mapping.case_id, mapping.activity, mapping.timestamp]

        warnings: list[str] = []
        # Drop pre-existing standard-named columns that would clash with the rename.
        clashes = [c for c in (CASE_COL, ACTIVITY_COL, TIMESTAMP_COL) if c in raw.columns and c not in chosen]
        df = raw.drop(columns=clashes).rename(columns=dict(zip(chosen, (CASE_COL, ACTIVITY_COL, TIMESTAMP_COL))))
        df[TIMESTAMP_COL] = pd.to_datetime(
            df[TIMESTAMP_COL], format="mixed", errors="coerce", utc=True, dayfirst=_is_day_first(df[TIMESTAMP_COL])
        )
        if df[TIMESTAMP_COL].isna().all():
            raise _column_error(
                raw,
                f"Column '{mapping.timestamp}' does not contain dates.",
                ["timestamp"],
                {**mapping.model_dump(), "timestamp": None},
                rejected=mapping.timestamp,
            )

        log = normalize_log(df, options.lifecycle, warnings)
        return ImportResult(
            source_format=self.format_name,
            log=log,
            columns=mapping,
            preview=_preview(raw),
            warnings=warnings,
        )
