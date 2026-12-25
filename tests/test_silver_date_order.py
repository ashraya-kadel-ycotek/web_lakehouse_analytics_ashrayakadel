"""Tests for choosing the next Silver date. They need no database.

Run from the repository root:
    uv run --no-project --with pytest --with psycopg2-binary \
        pytest tests/test_silver_date_order.py
"""

import sys
from contextlib import nullcontext
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from control import load_audit  # noqa: E402


@pytest.fixture
def next_date(monkeypatch):
    """Run next_silver_date on (date, status) rows given in date order."""

    def run(*rows):
        cursor = SimpleNamespace(execute=lambda sql: None, fetchall=lambda: rows)
        monkeypatch.setattr(load_audit, "_cursor", lambda: nullcontext(cursor))
        return load_audit.next_silver_date()

    return run


def test_oldest_unfinished_date_is_next(next_date):
    assert next_date(
        (date(2016, 8, 6), "complete"),
        (date(2016, 8, 7), "failed"),
        (date(2016, 8, 8), "pending"),
    ) == date(2016, 8, 7)


def test_nothing_to_build(next_date):
    assert next_date() is None
    assert next_date((date(2016, 8, 7), "complete")) is None


def test_failed_bronze_date_blocks_later_dates(next_date):
    assert next_date(
        (date(2016, 8, 7), "bronze_not_ready"), (date(2016, 8, 8), "pending")
    ) is None


def test_skipped_day_is_an_error(next_date):
    with pytest.raises(RuntimeError, match="no load for 2016-08-08"):
        next_date((date(2016, 8, 7), "complete"), (date(2016, 8, 9), "pending"))


def test_skipped_last_day_of_month_is_an_error(next_date):
    with pytest.raises(RuntimeError, match="no load for 2016-11-30"):
        next_date((date(2016, 11, 29), "complete"), (date(2016, 12, 1), "pending"))


def test_jump_to_a_new_month_is_allowed(next_date):
    assert next_date(
        (date(2016, 8, 7), "complete"), (date(2016, 11, 1), "pending")
    ) == date(2016, 11, 1)
