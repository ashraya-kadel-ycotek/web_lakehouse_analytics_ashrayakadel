"""Tests for choosing the dates to build and for their audit. They need no database.

Run from the repository root:
    uv run --no-project --with pytest --with psycopg2-binary \
        pytest tests/test_date_order.py
"""

import sys
from contextlib import nullcontext
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from control import load_audit  # noqa: E402
from transformation import layers  # noqa: E402


VERSION = datetime(2026, 12, 28, tzinfo=timezone.utc)


@pytest.fixture
def to_build(monkeypatch):
    """Run dates_to_build on (date, status) rows given in date order."""

    def run(*rows):
        rows = [(*row, VERSION) for row in rows]
        cursor = SimpleNamespace(execute=lambda sql: None, fetchall=lambda: rows)
        monkeypatch.setattr(load_audit, "_cursor", lambda: nullcontext(cursor))
        return list(load_audit.dates_to_build())

    return run


def test_every_unfinished_date_is_built_oldest_first(to_build):
    assert to_build(
        (date(2016, 8, 6), "complete"),
        (date(2016, 8, 7), "failed"),
        (date(2016, 8, 8), "stale"),
        (date(2016, 8, 9), "pending"),
    ) == [date(2016, 8, 7), date(2016, 8, 8), date(2016, 8, 9)]


def test_nothing_to_build(to_build):
    assert to_build() == []
    assert to_build((date(2016, 8, 7), "complete")) == []


def test_failed_bronze_date_blocks_later_dates(to_build):
    assert to_build(
        (date(2016, 8, 6), "pending"),
        (date(2016, 8, 7), "bronze_not_ready"),
        (date(2016, 8, 8), "pending"),
    ) == [date(2016, 8, 6)]


def test_days_after_a_missing_day_wait(to_build, caplog):
    loaded = [(date(2016, 11, day), "pending") for day in (4, 5, 6, 8, 9)]
    assert to_build(*loaded) == [date(2016, 11, day) for day in (4, 5, 6)]
    assert "Waiting for Bronze to load 2016-11-07" in caplog.text


def test_waiting_days_are_built_once_the_missing_day_is_loaded(to_build):
    done = [(date(2016, 11, day), "complete") for day in (4, 5, 6)]
    waiting = [(date(2016, 11, day), "pending") for day in (7, 8, 9)]
    assert to_build(*done, *waiting) == [date(2016, 11, day) for day in (7, 8, 9)]


def test_a_missing_first_day_of_a_month_is_noticed(to_build):
    assert to_build(
        (date(2016, 11, 30), "pending"), (date(2016, 12, 2), "pending")
    ) == [date(2016, 11, 30)]


def test_no_loaded_days_means_nothing_to_build(to_build):
    assert to_build() == []


@pytest.fixture
def audit(monkeypatch):
    """Audit three Gold dates; return the problem and the dates that passed."""

    def run(wrong_date=None, error_message=None, **wrong):
        days = [date(2016, 8, day) for day in (1, 2, 3)]
        counts = {
            (day.isoformat(), table): {
                "expected_rows": 5,
                "loaded_rows": 5,
                "bronze_versions": 1,
                "bronze_ingested_at": VERSION.isoformat(),
                **(wrong if day == wrong_date else {}),
            }
            for day in days
            for table in layers.AUDITED_TABLES["gold"]
        }
        passed = set()

        def finish(layer, table, day, run_id, **result):
            ok = (
                result["error_message"] is None
                and result["expected_rows"] == result["loaded_rows"]
            )
            if ok:
                passed.add(day.day)
            return "success" if ok else "failed"

        monkeypatch.setattr(layers, "read_row_counts", lambda *_: counts)
        monkeypatch.setattr(layers, "finish_load", finish)
        problem = layers.audit_layer(
            "gold", dict.fromkeys(days, VERSION), "run", error_message
        )
        return problem, passed

    return run


def test_audit_passes_every_date(audit):
    assert audit() == (None, {1, 2, 3})


def test_wrong_count_fails_that_date_and_later_ones(audit):
    problem, passed = audit(wrong_date=date(2016, 8, 2), loaded_rows=4)
    assert "2016-08-02" in problem
    assert passed == {1}


def test_changed_bronze_version_fails_that_date_and_later_ones(audit):
    problem, passed = audit(
        wrong_date=date(2016, 8, 2), bronze_ingested_at="2026-12-29T00:00:00+00:00"
    )
    assert "2016-08-02" in problem
    assert passed == {1}


def test_failed_task_fails_every_date(audit):
    assert audit(error_message="broken") == ("broken", set())
