"""Idempotency tests for the Bronze load.

They run the real load code against a temporary local Iceberg catalog and a fake
BigQuery client, so they need no Docker services, credentials or network.

Run from the repository root:
    uv run --no-project --with pytest --with google-cloud-bigquery \
        --with pyarrow==27.0.0 --with "pyiceberg[sql-sqlite,pyarrow,pyiceberg-core]==0.12.0" \
        pytest tests/test_bronze_idempotency.py
"""

import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pyarrow as pa
import pytest
from pyiceberg.catalog.sql import SqlCatalog

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ingestion import ga_bronze  # noqa: E402

DAY_1 = date(2016, 8, 1)
DAY_2 = date(2016, 8, 2)

SOURCE_SCHEMA = pa.schema(
    [
        ("fullVisitorId", pa.string()),
        ("visitId", pa.int64()),
        ("date", pa.string()),
        ("hits", pa.list_(pa.struct([("hitNumber", pa.int64())]))),
    ]
)


def sessions(day: date, count: int, first_visit_id: int = 1) -> list[dict]:
    return [
        {
            "fullVisitorId": f"visitor-{number}",
            "visitId": first_visit_id + number,
            "date": f"{day:%Y%m%d}",
            "hits": [{"hitNumber": 1}, {"hitNumber": 2}],
        }
        for number in range(count)
    ]


class FakeBigQuery:
    """Serves in-memory rows in place of the daily BigQuery tables."""

    def __init__(self):
        self.days = {}

    def get_table(self, table_id):
        name = table_id.split(".")[-1]
        return SimpleNamespace(name=name, num_rows=len(self.days[name]))

    def list_rows(self, table, page_size):
        rows = pa.Table.from_pylist(self.days[table.name], SOURCE_SCHEMA)
        return SimpleNamespace(to_arrow=lambda **_: rows)

    def set_day(self, day, rows):
        self.days[f"ga_sessions_{day:%Y%m%d}"] = rows


@pytest.fixture
def source(tmp_path, monkeypatch):
    catalog = SqlCatalog(
        "test",
        uri=f"sqlite:///{tmp_path}/catalog.db",
        warehouse=f"file://{tmp_path}",
    )
    catalog.create_namespace(ga_bronze.NAMESPACE)
    bigquery = FakeBigQuery()

    monkeypatch.setattr(ga_bronze, "_get_catalog", lambda: catalog)
    monkeypatch.setattr(ga_bronze, "_get_bigquery_client", lambda: bigquery)
    monkeypatch.setattr(
        ga_bronze,
        "_get_target_arrow_schema",
        lambda client: pa.schema(
            list(SOURCE_SCHEMA) + ga_bronze.METADATA_FIELDS
        ),
    )
    return bigquery


def load(day):
    ga_bronze.load_day(day, ga_bronze.check_source(day))


def bronze_rows(day=None):
    """Return the source columns held in Bronze, in a stable order."""
    table = ga_bronze._get_catalog().load_table(ga_bronze.TABLE_IDENTIFIER)
    rows = table.scan(
        selected_fields=tuple(SOURCE_SCHEMA.names)
    ).to_arrow().to_pylist()
    if day:
        rows = [row for row in rows if row["date"] == f"{day:%Y%m%d}"]
    return sorted(rows, key=lambda row: (row["date"], row["visitId"]))


def test_loading_a_day_twice_changes_nothing(source):
    source.set_day(DAY_1, sessions(DAY_1, 5))

    load(DAY_1)
    first = bronze_rows()
    load(DAY_1)

    assert len(first) == 5
    assert bronze_rows() == first
    assert ga_bronze.read_bronze_state(DAY_1)["loaded_rows"] == 5


def test_reloading_one_day_leaves_other_days_alone(source):
    source.set_day(DAY_1, sessions(DAY_1, 5))
    source.set_day(DAY_2, sessions(DAY_2, 3))
    load(DAY_1)
    load(DAY_2)
    other_day = bronze_rows(DAY_2)
    other_state = ga_bronze.read_bronze_state(DAY_2)

    load(DAY_1)

    assert len(bronze_rows()) == 8
    assert bronze_rows(DAY_2) == other_day
    assert ga_bronze.read_bronze_state(DAY_2) == other_state


def test_days_of_a_month_share_one_partition(source):
    for day in (DAY_1, DAY_2, date(2016, 9, 1)):
        source.set_day(day, sessions(day, 2))
        load(day)

    table = ga_bronze._get_catalog().load_table(ga_bronze.TABLE_IDENTIFIER)

    assert table.inspect.partitions().num_rows == 2


def test_reload_replaces_rows_that_left_the_source(source):
    source.set_day(DAY_1, sessions(DAY_1, 5))
    load(DAY_1)
    replacement = sessions(DAY_1, 2, first_visit_id=100)
    source.set_day(DAY_1, replacement)

    load(DAY_1)

    assert bronze_rows() == replacement


def test_failed_reload_keeps_the_previous_data(source, monkeypatch):
    source.set_day(DAY_1, sessions(DAY_1, 5))
    load(DAY_1)
    before = bronze_rows()

    # The source reports 5 rows but only 4 arrive.
    short = pa.Table.from_pylist(sessions(DAY_1, 4), SOURCE_SCHEMA)
    monkeypatch.setattr(
        source,
        "list_rows",
        lambda table, page_size: SimpleNamespace(to_arrow=lambda **_: short),
    )

    with pytest.raises(RuntimeError, match="Extraction count mismatch"):
        load(DAY_1)

    assert bronze_rows() == before
