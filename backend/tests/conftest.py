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

    def blocked(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("Real HTTP request attempted in a test")

    # Block the real network transport. FastAPI's TestClient uses its own
    # in-process transport, so API tests keep working.
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", blocked)


@pytest.fixture(scope="session")
def client(tmp_path_factory: pytest.TempPathFactory) -> TestClient:
    import app.main as main
    from app.llm import NameCache, NamingService

    # No API key in tests, whatever backend/.env says; cache in a temp dir.
    main.naming_service = NamingService(None, NameCache(tmp_path_factory.mktemp("llm-cache")), model="test-model")
    return TestClient(main.app)


@pytest.fixture(scope="session")
def repair_dataset_id(client: TestClient) -> str:
    with REPAIR_CSV.open("rb") as fh:
        resp = client.post("/upload", files={"file": ("repairExample.csv", fh, "text/csv")})
    assert resp.status_code == 200, resp.text
    return resp.json()["dataset_id"]
