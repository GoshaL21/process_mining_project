"""On-disk cache of parsed event logs (Parquet).

Parsing a large XES file with pm4py takes most of the pipeline's time (BPI
2017: 37 s, BPI 2019: 58 s). The normalised event table is small and fast to
reload, so we store it as Parquet the first time a file is imported.

Cache key = sha256(file bytes) + importer format + importer ``version`` +
import options (columns, lifecycle). A changed file gives a new hash, and a
changed importer should bump its ``version``. Either way the old entry is never
read again and is removed by the size-based pruning. Only the three standard
columns (case, activity, timestamp) are stored; nothing downstream reads the
other attributes.

ADDED by us (engineering, not part of the method).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from dataclasses import asdict
from pathlib import Path

import pandas as pd

from app.schemas import ColumnMapping, ColumnPreview
from importers.base import ACTIVITY_COL, CASE_COL, TIMESTAMP_COL, ImportOptions, Importer, ImportResult

log = logging.getLogger(__name__)

CORE_COLUMNS = [CASE_COL, ACTIVITY_COL, TIMESTAMP_COL]
DEFAULT_DIR = Path(__file__).resolve().parents[1] / ".cache" / "logs"
_CHUNK = 1 << 20


def file_sha256(path: Path) -> str:
    """Hash of the file contents (streamed, so large files need little memory)."""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(_CHUNK):
            h.update(chunk)
    return h.hexdigest()


def cache_key(file_hash: str, importer: Importer, options: ImportOptions) -> str:
    """Key over everything the normalised log depends on."""
    payload = json.dumps(
        {"file": file_hash, "format": importer.format_name, "version": importer.version, "options": asdict(options)},
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode()).hexdigest()[:32]


def slim(result: ImportResult) -> ImportResult:
    """Keep only the standard columns (the same result whether cached or not)."""
    if result.log is not None:
        result.log = result.log[CORE_COLUMNS].reset_index(drop=True)
    return result


class LogCache:
    """Directory of ``<key>.parquet`` + ``<key>.json`` (columns, preview, warnings, format)."""

    def __init__(self, directory: Path, max_entries: int = 20) -> None:
        self.directory = directory
        self.max_entries = max_entries

    def get(self, key: str) -> ImportResult | None:
        data, meta = self.directory / f"{key}.parquet", self.directory / f"{key}.json"
        if not (data.exists() and meta.exists()):
            return None
        try:
            info = json.loads(meta.read_text(encoding="utf-8"))
            df = pd.read_parquet(data)
        except Exception as exc:  # corrupt entry: ignore and re-import
            log.warning("Ignoring unreadable log cache entry %s: %s", key, exc)
            return None
        os.utime(data)  # mark as recently used for pruning
        return ImportResult(
            source_format=info["source_format"],
            log=df,
            columns=ColumnMapping(**info["columns"]) if info.get("columns") else None,
            preview=ColumnPreview(**info["preview"]) if info.get("preview") else None,
            warnings=list(info.get("warnings", [])),
        )

    def put(self, key: str, result: ImportResult) -> None:
        if result.log is None:
            return
        self.directory.mkdir(parents=True, exist_ok=True)
        data, meta = self.directory / f"{key}.parquet", self.directory / f"{key}.json"
        try:
            # write to temp names, then rename: a crash never leaves a half-written entry
            tmp_data, tmp_meta = data.with_suffix(".parquet.tmp"), meta.with_suffix(".json.tmp")
            result.log.to_parquet(tmp_data, index=False)
            tmp_meta.write_text(
                json.dumps(
                    {
                        "source_format": result.source_format,
                        "columns": result.columns.model_dump() if result.columns else None,
                        "preview": result.preview.model_dump() if result.preview else None,
                        "warnings": result.warnings,
                    }
                ),
                encoding="utf-8",
            )
            tmp_data.replace(data)
            tmp_meta.replace(meta)
        except Exception as exc:  # the cache must never break an import
            log.warning("Could not write log cache entry %s: %s", key, exc)
            return
        self._prune()

    def _prune(self) -> None:
        entries = sorted(self.directory.glob("*.parquet"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in entries[self.max_entries :]:
            old.unlink(missing_ok=True)
            old.with_suffix(".json").unlink(missing_ok=True)


def default_cache() -> LogCache | None:
    """Cache from the environment: ``LOG_CACHE=0`` disables it, ``LOG_CACHE_DIR`` moves it."""
    if os.environ.get("LOG_CACHE", "1").strip().lower() in {"0", "false", "no", "off"}:
        return None
    return LogCache(Path(os.environ.get("LOG_CACHE_DIR", DEFAULT_DIR)))


def load_with_cache(importer: Importer, path: Path, options: ImportOptions, cache: LogCache | None) -> tuple[ImportResult, bool]:
    """Import ``path`` through ``cache``. Returns (result, cache_hit)."""
    if cache is None:
        return slim(importer.load(path, options)), False
    key = cache_key(file_sha256(path), importer, options)
    hit = cache.get(key)
    if hit is not None:
        return hit, True
    result = slim(importer.load(path, options))
    cache.put(key, result)
    return result, False
