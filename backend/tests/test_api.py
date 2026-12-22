from __future__ import annotations

from fastapi.testclient import TestClient


def test_health(client: TestClient) -> None:
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert body["llm"] == {"configured": False, "model": "test-model"}


def test_llm_naming_without_key_never_fails(client: TestClient, repair_dataset_id: str) -> None:
    resp = client.post("/decompose", json={"dataset_id": repair_dataset_id, "llm_naming": True})
    assert resp.status_code == 200, resp.text
    g = resp.json()
    assert any("no API key" in w for w in g["warnings"])
    assert all(n["meta"]["naming"] == "fallback" for n in g["nodes"] if n["type"] == "subprocess")


def test_upload_returns_summary(client: TestClient, repair_dataset_id: str) -> None:
    datasets = client.get("/datasets").json()
    ds = next(d for d in datasets if d["dataset_id"] == repair_dataset_id)
    assert ds["source_format"] == "csv"
    assert ds["summary"]["num_cases"] == 1104


def test_upload_rejects_unknown_format(client: TestClient) -> None:
    resp = client.post("/upload", files={"file": ("x.txt", b"hello", "text/plain")})
    assert resp.status_code == 400


def test_decompose_returns_flat_dfg(client: TestClient, repair_dataset_id: str) -> None:
    resp = client.post("/decompose", json={"dataset_id": repair_dataset_id, "mode": "flat"})
    assert resp.status_code == 200, resp.text
    g = resp.json()
    assert g["view"] == "flat"
    assert len(g["nodes"]) == 10 and len(g["edges"]) == 25
    assert {n["type"] for n in g["nodes"]} == {"start", "end", "activity"}
    assert g["metrics"]["num_edges"] == 25
    assert g["warnings"] == []


def test_decompose_returns_hierarchy(client: TestClient, repair_dataset_id: str) -> None:
    resp = client.post("/decompose", json={"dataset_id": repair_dataset_id, "edge_threshold": 0.1})
    assert resp.status_code == 200, resp.text
    g = resp.json()
    assert g["view"] == "decomposed"
    assert any(n["type"] == "subprocess" for n in g["nodes"])
    assert "root" in g["views"]
    assert all(e["frequency"] >= 110.4 for e in g["edges"])


def test_upload_asks_for_columns_and_accepts_the_answer(client: TestClient) -> None:
    csv = b"Case ID,Activity,Start Date,End Date\n1,a,9.3.10 8:05,9.3.10 8:10\n1,b,25.3.10 9:00,25.3.10 9:05\n"
    resp = client.post("/upload", files={"file": ("calls.csv", csv, "text/csv")})
    assert resp.status_code == 422
    detail = resp.json()["detail"]
    assert detail["code"] == "columns_required" and detail["roles"] == ["timestamp"]

    s = detail["suggested"]
    form = {"case_column": s["case_id"], "activity_column": s["activity"], "timestamp_column": s["timestamp"]}
    resp = client.post("/upload", files={"file": ("calls.csv", csv, "text/csv")}, data=form)
    assert resp.status_code == 200, resp.text
    assert resp.json()["columns"] == {"case_id": "Case ID", "activity": "Activity", "timestamp": "End Date"}
    assert resp.json()["preview"]["columns"] == ["Case ID", "Activity", "Start Date", "End Date"]


def test_decompose_validation(client: TestClient, repair_dataset_id: str) -> None:
    assert client.post("/decompose", json={"dataset_id": "missing"}).status_code == 404
    bad = client.post("/decompose", json={"dataset_id": repair_dataset_id, "max_cluster_size": 1})
    assert bad.status_code == 422


def test_metrics_endpoint(client: TestClient, repair_dataset_id: str) -> None:
    client.post("/decompose", json={"dataset_id": repair_dataset_id})
    m = client.get(f"/metrics/{repair_dataset_id}").json()
    assert m["flat"]["num_activities"] == 8
    assert m["flat"]["top_level_nodes"] == 8
    assert m["decomposed"]["top_level_nodes"] < m["flat"]["top_level_nodes"]


def test_all_zero_weights_rejected(client: TestClient, repair_dataset_id: str) -> None:
    zero = {"directly_follows": 0, "co_occurrence": 0, "name_similarity": 0}
    resp = client.post("/decompose", json={"dataset_id": repair_dataset_id, "weights": zero})
    assert resp.status_code == 422
