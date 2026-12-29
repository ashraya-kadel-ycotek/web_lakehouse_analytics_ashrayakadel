"""Tests for the Bronze cleanup, on a temporary local Iceberg table.

Run from the repository root:
    uv run --no-project --with pytest --with google-cloud-bigquery \
        --with pyarrow==27.0.0 \
        --with "pyiceberg[sql-sqlite,pyarrow,pyiceberg-core]==0.12.0" \
        pytest tests/test_bronze_maintenance.py
"""

from datetime import date, datetime, timedelta, timezone

import pytest
from test_bronze_idempotency import bronze_rows, load, sessions, source  # noqa: F401

from ingestion import bronze_cleanup, ga_bronze

DAYS = [date(2016, 11, day) for day in (1, 2, 3, 15, 30)] + [date(2016, 12, 1)]


@pytest.fixture
def table(source):  # noqa: F811
    for day in DAYS:
        source.set_day(day, sessions(day, 4))
        load(day)
    return ga_bronze._get_catalog().load_table(ga_bronze.TABLE_IDENTIFIER)


def file_count(table):
    return len(list(table.scan().plan_files()))


def test_merging_keeps_every_row(table):
    before = bronze_rows()

    bronze_cleanup.merge_small_files(table)

    assert bronze_rows() == before
    # November 1 to 3, November 15, November 30, December 1.
    assert file_count(table) == 4


def test_merging_again_changes_nothing(table):
    bronze_cleanup.merge_small_files(table)
    version = table.current_snapshot()

    bronze_cleanup.merge_small_files(table)

    assert table.current_snapshot() == version


def test_reloading_a_merged_day_keeps_the_others(table, source):  # noqa: F811
    bronze_cleanup.merge_small_files(table)
    before = bronze_rows()

    load(DAYS[1])

    assert bronze_rows() == before


def test_expiring_keeps_recent_versions(table):
    versions = table.metadata.snapshots
    cutoff = datetime.fromtimestamp(versions[-2].timestamp_ms / 1000, timezone.utc)

    bronze_cleanup.expire_versions(table, cutoff)

    kept = {version.snapshot_id for version in table.metadata.snapshots}
    assert versions[-2].snapshot_id in kept
    assert versions[0].snapshot_id not in kept


def test_only_unused_files_are_deleted(table):
    before = bronze_rows()
    bronze_cleanup.merge_small_files(table)
    previous = table.metadata.snapshots[-2].snapshot_id

    # Every old version still needs its files.
    assert bronze_cleanup.delete_unused_files(table, timedelta(0)) == 0

    bronze_cleanup.expire_versions(table, datetime.now(timezone.utc))
    # Young files are protected.
    assert bronze_cleanup.delete_unused_files(table) == 0
    assert bronze_cleanup.delete_unused_files(table, timedelta(0)) >= len(DAYS)

    assert bronze_rows() == before
    with pytest.raises(ValueError):
        table.scan(snapshot_id=previous).to_arrow()
