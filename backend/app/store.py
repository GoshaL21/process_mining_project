"""In-memory dataset store.

Datasets live only for the lifetime of the server process (enough for a demo;
listed as a limitation). Swap this class for a disk/DB-backed one if needed.
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass

from app.schemas import DatasetInfo, ProcessGraph
from importers.base import ImportResult


@dataclass
class Dataset:
    dataset_id: str
    filename: str
    data: ImportResult
    last_graph: ProcessGraph | None = None  # result of the latest /decompose call

    def info(self) -> DatasetInfo:
        return DatasetInfo(
            dataset_id=self.dataset_id,
            filename=self.filename,
            source_format=self.data.source_format,
            summary=self.data.summary,
        )


class DatasetStore:
    def __init__(self) -> None:
        self._items: dict[str, Dataset] = {}
        self._lock = threading.Lock()

    def add(self, filename: str, data: ImportResult) -> Dataset:
        ds = Dataset(dataset_id=uuid.uuid4().hex[:12], filename=filename, data=data)
        with self._lock:
            self._items[ds.dataset_id] = ds
        return ds

    def get(self, dataset_id: str) -> Dataset | None:
        return self._items.get(dataset_id)

    def all(self) -> list[Dataset]:
        return list(self._items.values())


store = DatasetStore()
