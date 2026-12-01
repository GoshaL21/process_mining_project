from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SAMPLES = Path(__file__).resolve().parents[2] / "data" / "samples"
REPAIR_CSV = SAMPLES / "repairExample.csv"


@pytest.fixture(scope="session")
def client() -> TestClient:
    from app.main import app

    return TestClient(app)


@pytest.fixture(scope="session")
def repair_dataset_id(client: TestClient) -> str:
    with REPAIR_CSV.open("rb") as fh:
        resp = client.post("/upload", files={"file": ("repairExample.csv", fh, "text/csv")})
    assert resp.status_code == 200, resp.text
    return resp.json()["dataset_id"]
