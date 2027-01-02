"""Open Gold for the AI analyst: read-only, and locked against everything else."""

import os
import threading

import duckdb

MAX_ROWS = 50
MAX_SECONDS = 20

_connection: duckdb.DuckDBPyConnection | None = None
_one_query = threading.Lock()


class Refused(ValueError):
    """A question that cannot be answered. The text tells the AI what to do instead."""


def text(value: str) -> str:
    """Write a value as SQL text. Secrets and settings accept no parameters."""
    return "'" + value.replace("'", "''") + "'"


def connect() -> duckdb.DuckDBPyConnection:
    """Return a connection that can only read DuckLake. The tables are in lake.gold."""
    env = os.environ
    files = f"s3://{env['DUCKLAKE_BUCKET']}/lakehouse/"
    db = duckdb.connect(config={"memory_limit": "1GB", "threads": 4})
    for extension in ("httpfs", "postgres", "ducklake"):
        db.install_extension(extension)
        db.load_extension(extension)

    db.execute(f"""
        create secret storage (
            type s3, key_id {text(env["AI_S3_ACCESS_KEY"])}, secret {text(env["AI_S3_SECRET_KEY"])},
            endpoint {text(env.get("AI_S3_ENDPOINT", "localhost:9000"))},
            region 'local-01', url_style 'path', use_ssl false, scope {text(files)}
        )
    """)
    db.execute(f"""
        create secret catalog (
            type postgres, host {text(env.get("AI_DB_HOST", "localhost"))},
            port {int(env.get("AI_DB_PORT", "5432"))}, database 'ducklake_catalog',
            user 'ai_reader', password {text(env["AI_READER_DB_PASSWORD"])}
        )
    """)
    db.execute(f"""
        attach 'ducklake:postgres:' as lake (
            data_path {text(files)}, meta_secret 'catalog', meta_schema 'ducklake', read_only
        )
    """)

    db.execute("use lake.gold")

    # From here on: no other files, no internet, no new databases, and no way back.
    db.execute(f"set allowed_directories = [{text(files + 'gold/')}]")
    db.execute("set enable_external_access = false")
    db.execute("set lock_configuration = true")
    return db


def run(
    sql: str, values: list | tuple = (), most: int = MAX_ROWS
) -> tuple[list[str], list[tuple], bool]:
    """Run one query. Return its columns, its rows, and whether rows were left out."""
    global _connection
    with _one_query:
        for last_try in (False, True):
            _connection = _connection or connect()
            clock = threading.Timer(MAX_SECONDS, _connection.interrupt)
            clock.start()
            try:
                result = _connection.execute(sql, values)
                columns = [column[0] for column in result.description]
                rows = result.fetchmany(most + 1)
                return columns, rows[:most], len(rows) > most
            except duckdb.InterruptException:
                raise Refused(
                    f"The query took longer than {MAX_SECONDS} seconds. Ask for less."
                ) from None
            except (duckdb.InternalException, duckdb.FatalException, duckdb.IOException):
                # DuckDB sometimes fails while it reads a file. A new connection helps.
                _connection = None
                if last_try:
                    raise
            finally:
                clock.cancel()
