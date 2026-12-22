from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SAMPLES = Path(__file__).resolve().parents[2] / "data" / "samples"
REPAIR_CSV = SAMPLES / "repairExample.csv"


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests must never call a real LLM API: any HTTP request fails the test."""
    import httpx
    import httpx2  # used by the Anthropic SDK

    def blocked(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("Real HTTP request attempted in a test")

    # Block the real network transport. FastAPI's TestClient uses its own
    # in-process transport, so API tests keep working.
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", blocked)
    monkeypatch.setattr(httpx2.HTTPTransport, "handle_request", blocked)


@pytest.fixture(autouse=True)
def _log_cache_in_tmp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Never read or write the real parsed-log cache (backend/.cache/logs) in tests."""
    monkeypatch.setenv("LOG_CACHE_DIR", str(tmp_path / "log-cache"))


@pytest.fixture(scope="session")
def client(tmp_path_factory: pytest.TempPathFactory) -> TestClient:
    import app.main as main
    from app.llm import NameCache, NamingService
    from importers import LogCache

    # No API key in tests, whatever backend/.env says; cache in a temp dir.
    main.naming_service = NamingService(None, NameCache(tmp_path_factory.mktemp("llm-cache")), model="test-model")
    main.log_cache = LogCache(tmp_path_factory.mktemp("log-cache"))
    return TestClient(main.app)


@pytest.fixture(scope="session")
def repair_dataset_id(client: TestClient) -> str:
    with REPAIR_CSV.open("rb") as fh:
        resp = client.post("/upload", files={"file": ("repairExample.csv", fh, "text/csv")})
    assert resp.status_code == 200, resp.text
    return resp.json()["dataset_id"]
