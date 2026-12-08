"""LLM naming: fake provider only, no real API calls (see conftest._no_network)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.llm import ClusterInfo, NameCache, NamingService
from app.llm.cache import cache_key
from app.llm.naming import load_prompt, parse_reply, render_user_prompt
from app.llm.provider import LLMError
from app.schemas import DecomposeParams, EdgeWeights
from decomposition import run_pipeline
from importers import load_file
from tests.conftest import REPAIR_CSV


class FakeProvider:
    """Records prompts; replies with ``reply(ids)`` or raises ``error``."""

    def __init__(self, reply=None, error: Exception | None = None, model: str = "fake/model") -> None:
        self.model = model
        self.calls: list[tuple[str, str]] = []
        self._reply = reply or (lambda ids: {"clusters": [{"id": i, "name": f"Phase {i[-1]} Work", "short_description": f"Does {i}."} for i in ids]})
        self._error = error

    def complete(self, system: str, user: str) -> str:
        self.calls.append((system, user))
        if self._error:
            raise self._error
        ids = [c["id"] for c in json.loads(user[user.index("["):])]
        out = self._reply(ids)
        return out if isinstance(out, str) else json.dumps(out)


def clusters(n: int = 3) -> list[ClusterInfo]:
    return [
        ClusterInfo(id=f"sp::{i}", activities=[f"A{i}", f"B{i}"], transitions=[(f"A{i}", f"B{i}", 5)], fallback=f"A{i} +1")
        for i in range(1, n + 1)
    ]


def service(tmp_path: Path, provider=None, batch_size: int = 25) -> NamingService:
    return NamingService(provider, NameCache(tmp_path), model="fake/model", batch_size=batch_size)


# ---- prompt ---------------------------------------------------------------- #
def test_prompt_file_is_versioned_and_renders() -> None:
    system, template = load_prompt("naming_v1")
    assert "2 to 4 words" in system and '"clusters"' in system
    user = render_user_prompt(template, clusters(1), "10 cases, 2 activities")
    assert "10 cases, 2 activities" in user and '"A1 -> B1 (5)"' in user and "{clusters_json}" not in user


# ---- JSON validation ------------------------------------------------------- #
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ('{"clusters": [{"id": "sp::1", "name": "Order Handling", "short_description": "x"}]}', {"sp::1": ("Order Handling", "x")}),
        ('```json\n{"clusters": [{"id": "sp::1", "name": "Order Handling", "short_description": "x"}]}\n```', {"sp::1": ("Order Handling", "x")}),
        ('{"name": "Order Handling", "short_description": "x"}', {"sp::1": ("Order Handling", "x")}),  # single-cluster shape
        ('{"clusters": [{"id": "sp::1", "name": "  Order   Handling. ", "short_description": 5}]}', {"sp::1": ("Order Handling", "")}),
        ('{"clusters": [{"id": "sp::1", "name": "Repair"}]}', {"sp::1": ("Repair", "")}),  # 1 word is accepted
        ('{"clusters": [{"id": "sp::1", "name": "Order Intake And Credit Check"}]}', {"sp::1": ("Order Intake And Credit Check", "")}),  # 5 words
    ],
)
def test_parse_reply_accepts_valid(raw: str, expected: dict) -> None:
    valid, problems = parse_reply(raw, ["sp::1"])
    assert valid == expected and problems == []


@pytest.mark.parametrize(
    "raw",
    [
        "not json at all",
        '{"names": []}',
        '{"clusters": [{"id": "sp::9", "name": "Order Handling"}]}',  # unknown id
        '{"clusters": [{"id": "sp::1", "name": ""}]}',  # empty
        '{"clusters": [{"id": "sp::1", "name": "One Two Three Four Five Six"}]}',  # 6 words
        '{"clusters": [{"id": "sp::1", "name": 42}]}',
        '{"clusters": [{"id": "sp::1", "name": "' + "Very " * 10 + 'Long"}]}',
    ],
)
def test_parse_reply_rejects_invalid(raw: str) -> None:
    valid, problems = parse_reply(raw, ["sp::1"])
    assert valid == {} and problems


def test_parse_reply_keeps_valid_entries_of_partly_bad_reply() -> None:
    raw = json.dumps({"clusters": [{"id": "sp::1", "name": "Order Handling"}, {"id": "sp::2", "name": ""}]})
    valid, problems = parse_reply(raw, ["sp::1", "sp::2"])
    assert set(valid) == {"sp::1"} and problems


# ---- batching ---------------------------------------------------------------- #
def test_all_clusters_in_one_request(tmp_path: Path) -> None:
    fake = FakeProvider()
    names, warnings = service(tmp_path, fake).name_clusters(clusters(3))
    assert len(fake.calls) == 1
    assert {n.source for n in names.values()} == {"llm"}
    assert names["sp::2"].name == "Phase 2 Work" and warnings == []


def test_batch_size_splits_requests(tmp_path: Path) -> None:
    fake = FakeProvider()
    service(tmp_path, fake, batch_size=2).name_clusters(clusters(5))
    assert len(fake.calls) == 3


# ---- cache ------------------------------------------------------------------- #
def test_cache_hit_avoids_second_call_and_survives_restart(tmp_path: Path) -> None:
    fake = FakeProvider()
    service(tmp_path, fake).name_clusters(clusters(2))
    fresh = FakeProvider()
    names, _ = service(tmp_path, fresh).name_clusters(clusters(2))  # new cache object reads the file
    assert fresh.calls == []
    assert {n.source for n in names.values()} == {"cache"}


def test_cache_works_offline_without_key(tmp_path: Path) -> None:
    service(tmp_path, FakeProvider()).name_clusters(clusters(1))
    names, warnings = service(tmp_path, None).name_clusters(clusters(1))
    assert names["sp::1"].source == "cache" and warnings == []


def test_cache_key_depends_on_activity_set_model_and_prompt() -> None:
    k = cache_key(["B", "A", "A"], "m1", "naming_v1")
    assert k == cache_key(["A", "B"], "m1", "naming_v1")
    assert k != cache_key(["A", "B", "C"], "m1", "naming_v1")
    assert k != cache_key(["A", "B"], "m2", "naming_v1")
    assert k != cache_key(["A", "B"], "m1", "naming_v2")


def test_corrupt_cache_file_is_ignored(tmp_path: Path) -> None:
    (tmp_path / "llm_names.json").write_text("{broken")
    names, _ = service(tmp_path, FakeProvider()).name_clusters(clusters(1))
    assert names["sp::1"].source == "llm"


# ---- fallback ---------------------------------------------------------------- #
def test_no_key_falls_back(tmp_path: Path) -> None:
    names, warnings = service(tmp_path, None).name_clusters(clusters(2))
    assert [n.name for n in names.values()] == ["A1 +1", "A2 +1"]
    assert {n.source for n in names.values()} == {"fallback"} and "no API key" in warnings[0]


@pytest.mark.parametrize("error", [LLMError("LLM request timed out after 30s"), TimeoutError("t"), RuntimeError("boom")])
def test_provider_error_falls_back(tmp_path: Path, error: Exception) -> None:
    names, warnings = service(tmp_path, FakeProvider(error=error)).name_clusters(clusters(2))
    assert {n.source for n in names.values()} == {"fallback"} and "failed" in warnings[0]


def test_invalid_json_falls_back_and_is_not_cached(tmp_path: Path) -> None:
    bad = FakeProvider(reply=lambda ids: "Sure! Here are the names: ...")
    names, warnings = service(tmp_path, bad).name_clusters(clusters(1))
    assert names["sp::1"].source == "fallback" and "not valid JSON" in warnings[0]
    assert len(NameCache(tmp_path)) == 0


# ---- pipeline integration ------------------------------------------------------ #
@pytest.fixture(scope="module")
def data():
    return load_file(REPAIR_CSV, REPAIR_CSV.name)


def test_llm_naming_changes_labels_but_not_the_decomposition(data, tmp_path: Path) -> None:
    params = DecomposeParams(dataset_id="t", max_cluster_size=3, weights=EdgeWeights(directly_follows=1, co_occurrence=0))
    plain = run_pipeline(data, params)
    fake = FakeProvider()
    named = run_pipeline(data, params.model_copy(update={"llm_naming": True}), namer=service(tmp_path, fake))

    assert len(fake.calls) == 1  # all subprocesses in one request
    # identical structure, edges and metrics
    assert [(n.id, n.parent, n.type) for n in plain.nodes] == [(n.id, n.parent, n.type) for n in named.nodes]
    assert plain.edges == named.edges and plain.metrics == named.metrics and plain.hierarchy == named.hierarchy
    # only subprocess labels changed, with the fallback kept in meta
    subs = [n for n in named.nodes if n.type == "subprocess"]
    assert subs and all(n.meta["naming"] == "llm" and n.meta["fallback_name"] for n in subs)
    assert all(named.views[n.id].label == n.label for n in subs)
    # the prompt contains activities, transitions and context
    user = fake.calls[0][1]
    assert "Test Repair" in user and "frequent_transitions" in user and "siblings" in user


def test_llm_naming_without_service_warns(data) -> None:
    g = run_pipeline(data, DecomposeParams(dataset_id="t", llm_naming=True))
    assert any("no naming service" in w for w in g.warnings)
    assert all(n.meta.get("naming") == "fallback" for n in g.nodes if n.type == "subprocess")


def test_subprocess_meta_lists_activities_by_frequency(data) -> None:
    g = run_pipeline(data, DecomposeParams(dataset_id="t"))
    counts = {n.label: n.frequency for n in g.nodes if n.type == "activity"}
    for sp in (n for n in g.nodes if n.type == "subprocess"):
        acts = sp.meta["activities"]
        assert len(acts) == sp.meta["num_activities"]
        assert [counts[a] for a in acts] == sorted((counts[a] for a in acts), reverse=True)
