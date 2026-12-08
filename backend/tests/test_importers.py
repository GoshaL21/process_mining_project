from __future__ import annotations

from pathlib import Path

import pytest

from importers import LogImportError, load_file
from importers.base import ACTIVITY_COL, CASE_COL, ImportOptions
from tests.conftest import REPAIR_CSV, SAMPLES


def test_csv_autodetects_disco_style_columns() -> None:
    r = load_file(REPAIR_CSV, REPAIR_CSV.name)
    assert r.columns is not None
    assert (r.columns.case_id, r.columns.activity, r.columns.timestamp) == (
        "Case ID",
        "Activity",
        "Complete Timestamp",
    )
    s = r.summary
    assert s is not None
    assert (s.num_cases, s.num_activities) == (1104, 8)
    assert s.num_events == 7733  # one 'start' lifecycle event is dropped


def test_csv_and_xes_give_same_log() -> None:
    csv = load_file(REPAIR_CSV, REPAIR_CSV.name).summary
    xes = load_file(SAMPLES / "repairExample.xes", "repairExample.xes").summary
    assert csv == xes


def test_lifecycle_filter_can_be_disabled() -> None:
    r = load_file(REPAIR_CSV, REPAIR_CSV.name, ImportOptions(lifecycle=None))
    assert r.summary is not None and r.summary.num_events == 7734


def test_events_sorted_within_case() -> None:
    log = load_file(REPAIR_CSV, REPAIR_CSV.name).log
    assert log is not None
    first_case = log[log[CASE_COL] == "1"][ACTIVITY_COL].tolist()
    assert first_case[:2] == ["Register", "Analyze Defect"]


def test_unknown_column_and_extension(tmp_path: Path) -> None:
    with pytest.raises(LogImportError):
        load_file(REPAIR_CSV, REPAIR_CSV.name, ImportOptions(case_column="nope"))
    bad = tmp_path / "x.txt"
    bad.write_text("a,b\n1,2\n")
    with pytest.raises(LogImportError):
        load_file(bad, bad.name)


def test_csv_without_detectable_columns(tmp_path: Path) -> None:
    f = tmp_path / "x.csv"
    f.write_text("foo,bar\n1,2\n")
    with pytest.raises(LogImportError, match="case id"):
        load_file(f, f.name)


# --------------------------------------------------------------------------- #
# Parsed-log cache (importers/cache.py)
# --------------------------------------------------------------------------- #
from importers import get_importer  # noqa: E402
from importers.cache import CORE_COLUMNS, LogCache, load_with_cache  # noqa: E402


def _copy(src: Path, dst: Path) -> Path:
    dst.write_bytes(src.read_bytes())
    return dst


def test_cache_hit_returns_the_same_log(tmp_path: Path) -> None:
    cache = LogCache(tmp_path / "c")
    imp, opts = get_importer("x.xes"), ImportOptions()
    path = _copy(SAMPLES / "repairExample.xes", tmp_path / "r.xes")
    first, hit1 = load_with_cache(imp, path, opts, cache)
    second, hit2 = load_with_cache(imp, path, opts, cache)
    assert (hit1, hit2) == (False, True)
    assert list(second.log.columns) == CORE_COLUMNS
    assert second.log.equals(first.log)
    assert second.columns == first.columns and second.warnings == first.warnings
    assert second.summary == first.summary


def test_cached_and_uncached_results_are_identical(tmp_path: Path) -> None:
    cached = load_file(REPAIR_CSV, REPAIR_CSV.name, cache=LogCache(tmp_path))
    plain = load_file(REPAIR_CSV, REPAIR_CSV.name, cache=None)
    assert cached.log.equals(plain.log)


def test_cache_invalidates_when_the_file_changes(tmp_path: Path) -> None:
    cache = LogCache(tmp_path / "c")
    imp, opts = get_importer("x.csv"), ImportOptions()
    path = _copy(REPAIR_CSV, tmp_path / "r.csv")
    full, _ = load_with_cache(imp, path, opts, cache)
    lines = path.read_text().splitlines()
    path.write_text("\n".join(lines[:200]) + "\n")  # same name, different content
    short, hit = load_with_cache(imp, path, opts, cache)
    assert not hit
    assert len(short.log) < len(full.log)


def test_cache_invalidates_on_importer_version_or_options(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cache = LogCache(tmp_path / "c")
    imp = get_importer("x.csv")
    load_with_cache(imp, REPAIR_CSV, ImportOptions(), cache)
    assert load_with_cache(imp, REPAIR_CSV, ImportOptions(), cache)[1]
    assert not load_with_cache(imp, REPAIR_CSV, ImportOptions(lifecycle=None), cache)[1]
    monkeypatch.setattr(type(imp), "version", "999")
    assert not load_with_cache(imp, REPAIR_CSV, ImportOptions(), cache)[1]


def test_corrupt_cache_entry_is_ignored(tmp_path: Path) -> None:
    cache = LogCache(tmp_path / "c")
    imp, opts = get_importer("x.csv"), ImportOptions()
    first, _ = load_with_cache(imp, REPAIR_CSV, opts, cache)
    for f in (tmp_path / "c").glob("*.parquet"):
        f.write_bytes(b"not parquet")
    again, hit = load_with_cache(imp, REPAIR_CSV, opts, cache)
    assert not hit and again.log.equals(first.log)


def test_cache_keeps_at_most_max_entries(tmp_path: Path) -> None:
    cache = LogCache(tmp_path / "c", max_entries=1)
    imp = get_importer("x.csv")
    load_with_cache(imp, REPAIR_CSV, ImportOptions(), cache)
    load_with_cache(imp, REPAIR_CSV, ImportOptions(lifecycle=None), cache)
    assert len(list((tmp_path / "c").glob("*.parquet"))) == 1
