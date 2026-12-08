"""On-disk cache of LLM names, so the demo is repeatable and works offline
after the first run.

Key = SHA-256 of (sorted set of the cluster's activities, model, prompt
version). The context (parent/sibling names) is deliberately not part of the
key: the same set of activities keeps its name across runs and parameter
changes, which keeps the demo stable.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CACHE_FILE = "llm_names.json"


def cache_key(activities: list[str], model: str, prompt_version: str) -> str:
    """Stable key: independent of activity order and duplicates."""
    blob = json.dumps(
        {"activities": sorted(set(activities)), "model": model, "prompt": prompt_version},
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class NameCache:
    """A small JSON file ``{key: {name, short_description, model, ...}}``."""

    def __init__(self, directory: Path) -> None:
        self.path = Path(directory) / CACHE_FILE
        self._lock = threading.Lock()
        self._data: dict[str, dict[str, Any]] = self._read()

    def _read(self) -> dict[str, dict[str, Any]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}  # missing or corrupt cache = empty cache, never an error

    def get(self, key: str) -> dict[str, Any] | None:
        entry = self._data.get(key)
        return entry if isinstance(entry, dict) and isinstance(entry.get("name"), str) else None

    def put(self, key: str, entry: dict[str, Any]) -> None:
        with self._lock:
            self._data[key] = {**entry, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            self._write()

    def _write(self) -> None:
        """Atomic write (temp file + rename) so a crash never leaves half a file."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self._data, fh, ensure_ascii=False, indent=1, sort_keys=True)
            os.replace(tmp, self.path)
        except OSError:
            pass  # caching is best effort; naming still works without it

    def __len__(self) -> int:
        return len(self._data)
