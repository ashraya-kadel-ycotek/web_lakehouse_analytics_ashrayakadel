"""The AI analyst can read Gold and nothing else.

Needs the running containers. Nothing is changed: every attempt to write must fail.
Run from the repository root:
    uv run --no-project --env-file .env --with pytest --with duckdb==1.5.2 \
        pytest tests/test_gold_access.py
"""

import os
import sys
from pathlib import Path

import duckdb
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))

if "AI_READER_DB_PASSWORD" not in os.environ:
    pytest.skip("needs the running containers and .env", allow_module_level=True)

import gold  # noqa: E402

LAKE = f"s3://{os.environ['DUCKLAKE_BUCKET']}/lakehouse"


@pytest.fixture(scope="module")
def locked():
    return gold.connect()


@pytest.fixture(scope="module")
def unlocked():
    """The same two users without the lock of DuckDB, to test the users alone."""
    db = duckdb.connect()
    db.execute("load httpfs; load postgres")
    db.execute(f"""
        create secret (type s3, key_id {gold.text(os.environ["AI_S3_ACCESS_KEY"])},
            secret {gold.text(os.environ["AI_S3_SECRET_KEY"])}, endpoint 'localhost:9000',
            region 'local-01', url_style 'path', use_ssl false)
    """)
    db.execute(f"""
        create secret catalog (type postgres, host 'localhost', port 5432, user 'ai_reader',
            database 'ducklake_catalog', password {gold.text(os.environ["AI_READER_DB_PASSWORD"])})
    """)
    db.execute("attach '' as pg (type postgres, secret catalog)")
    return db


def one_file(db, schema: str) -> str:
    """Return the address of one file of Silver or Gold."""
    path = db.execute(f"""
        select s.path || t.path || f.path
        from pg.ducklake.ducklake_data_file f
        join pg.ducklake.ducklake_table t using (table_id)
        join pg.ducklake.ducklake_schema s using (schema_id)
        where s.schema_name = '{schema}' and f.end_snapshot is null and t.end_snapshot is null
        limit 1
    """).fetchone()[0]
    return f"{LAKE}/{path}"


def test_gold_gives_the_known_totals(locked):
    row = locked.execute(
        "select sum(revenue)::double, sum(transactions), count(*) from lake.gold.fct_sessions"
    ).fetchone()
    assert row == pytest.approx((522574.73, 3851, 319982), abs=0.005)


def test_every_gold_table_can_be_read(locked):
    tables = locked.execute(
        "select table_name from duckdb_tables() where database_name = 'lake' and schema_name = 'gold'"
    ).fetchall()
    assert len(tables) == 15
    for (table,) in tables:
        assert locked.execute(f"select * from lake.gold.{table} limit 1").fetchone()


@pytest.mark.parametrize(
    "sql",
    [
        "select * from lake.silver.slv_sessions limit 1",
        "update lake.gold.fct_sessions set revenue = 0",
        "delete from lake.gold.fct_sessions",
        "create table lake.gold.test_table (a int)",
        "drop table lake.gold.fct_sessions",
        "select * from read_text('/etc/passwd')",
        "select * from read_csv('https://example.com/data.csv')",
        "copy (select 1) to '/tmp/test_file.csv'",
        f"copy (select 1) to '{LAKE}/gold/test_file.parquet'",
        "attach '/tmp/test_file.db' as other",
        "attach '' as other (type postgres, secret catalog)",
        "install spatial from community",
        "set enable_external_access = true",
        "set allowed_directories = ['/']",
    ],
)
def test_the_locked_connection_blocks(locked, sql):
    with pytest.raises(duckdb.Error, match="read-only|disabled (by|through) configuration|been locked|403"):
        locked.execute(sql).fetchall()


def test_passwords_cannot_be_read(locked):
    shown = str(locked.execute("select * from duckdb_secrets()").fetchall())
    assert os.environ["AI_S3_SECRET_KEY"] not in shown
    assert os.environ["AI_READER_DB_PASSWORD"] not in shown


def test_the_storage_user_reads_only_gold(unlocked):
    assert unlocked.execute(f"select count(*) from '{one_file(unlocked, 'gold')}'").fetchone()
    with pytest.raises(duckdb.Error, match="403|Forbidden"):
        unlocked.execute(f"select count(*) from '{one_file(unlocked, 'silver')}'")


@pytest.mark.parametrize("folder", ["gold", "silver"])
def test_the_storage_user_cannot_write_or_list(unlocked, folder):
    with pytest.raises(duckdb.Error, match="403|Forbidden"):
        unlocked.execute(f"copy (select 1) to '{LAKE}/{folder}/test_file.parquet'")
    with pytest.raises(duckdb.Error, match="403|Forbidden"):
        unlocked.execute(f"select * from glob('{LAKE}/{folder}/**')").fetchall()


@pytest.mark.parametrize(
    "sql",
    [
        "delete from ducklake.ducklake_table",
        "create table ducklake.test_table (a int)",
        "create table public.test_table (a int)",
        "select * from control.load_audit",
    ],
)
def test_the_catalog_user_cannot(unlocked, sql):
    with pytest.raises(duckdb.Error, match="permission denied"):
        unlocked.execute("call postgres_execute('pg', ?)", [sql])
