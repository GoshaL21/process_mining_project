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
