"""Importer registry. To add a format (e.g. BPMN), implement ``Importer`` and
append an instance to ``IMPORTERS`` — nothing else needs to change."""

from __future__ import annotations

from pathlib import Path

from importers.base import LogImportError, ImportOptions, Importer, ImportResult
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


def load_file(path: Path, filename: str, options: ImportOptions | None = None) -> ImportResult:
    """Pick the importer by ``filename`` and load ``path``."""
    return get_importer(filename).load(path, options or ImportOptions())


__all__ = ["IMPORTERS", "LogImportError", "ImportOptions", "ImportResult", "Importer", "get_importer", "load_file"]
