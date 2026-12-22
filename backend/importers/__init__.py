"""Importer registry. To add a format (e.g. BPMN), implement ``Importer`` and
append an instance to ``IMPORTERS`` — nothing else needs to change."""

from __future__ import annotations

from pathlib import Path

from importers.base import ColumnMappingError, LogImportError, ImportOptions, Importer, ImportResult
from importers.cache import LogCache, default_cache, load_with_cache
from importers.csv_importer import CsvImporter
from importers.xes_importer import XesImporter

IMPORTERS: list[Importer] = [CsvImporter(), XesImporter()]


def supported_extensions() -> list[str]:
    return [ext for imp in IMPORTERS for ext in imp.extensions]


def get_importer(filename: str) -> Importer:
    for imp in IMPORTERS:
        if imp.can_handle(filename):
            return imp
    raise LogImportError(f"Unsupported file type '{filename}'. Supported: {supported_extensions()}")


_DEFAULT = object()


def load_file(
    path: Path, filename: str, options: ImportOptions | None = None, cache: LogCache | None | object = _DEFAULT
) -> ImportResult:
    """Pick the importer by ``filename`` and load ``path`` through the parsed-log
    cache (``cache=None`` disables it; default: ``default_cache()``)."""
    log_cache = default_cache() if cache is _DEFAULT else cache
    result, _hit = load_with_cache(get_importer(filename), path, options or ImportOptions(), log_cache)  # type: ignore[arg-type]
    return result


__all__ = ["IMPORTERS", "LogCache", "default_cache", "load_with_cache", "ColumnMappingError", "LogImportError", "ImportOptions", "ImportResult", "Importer", "get_importer", "load_file"]
