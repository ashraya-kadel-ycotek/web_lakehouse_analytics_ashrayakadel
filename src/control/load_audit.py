"""Record load attempts in control.load_audit (PostgreSQL).

One row is one attempt to load one table for one source date. A new attempt adds
a row, so the history of failures and reruns is kept.
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from datetime import date, datetime, timedelta

import psycopg2


@contextmanager
def _cursor():
    """Open one short transaction: commit on success, roll back on error."""
    connection = psycopg2.connect(
        host=os.environ["CONTROL_DB_HOST"],
        dbname=os.environ["CONTROL_DB_NAME"],
        user=os.environ["CONTROL_DB_USER"],
        password=os.environ["CONTROL_DB_PASSWORD"],
        connect_timeout=10,
    )
    try:
        with connection, connection.cursor() as cursor:
            yield cursor
    finally:
        connection.close()


def start_load(
    layer: str,
    table_name: str,
    source_date: date,
    run_id: str,
) -> None:
    """Add a 'running' row.

    A row still marked 'running' for the same table and date belongs to an
    attempt that never finished, so it is closed as failed first.
    """
    with _cursor() as cursor:
        cursor.execute(
            """
            UPDATE control.load_audit
            SET status = 'failed',
                error_message = 'Interrupted: replaced by a newer attempt.',
                finished_at = now()
            WHERE layer = %s AND table_name = %s AND source_date = %s
              AND status = 'running'
            """,
            (layer, table_name, source_date),
        )
        cursor.execute(
            """
            INSERT INTO control.load_audit
                (layer, table_name, source_date, run_id, status)
            VALUES (%s, %s, %s, %s, 'running')
            """,
            (layer, table_name, source_date, run_id),
        )


def finish_load(
    layer: str,
    table_name: str,
    source_date: date,
    run_id: str,
    *,
    expected_rows: int | None = None,
    loaded_rows: int | None = None,
    batch_id: str | None = None,
    bronze_ingested_at: datetime | None = None,
    error_message: str | None = None,
) -> str:
    """Close this run's 'running' row and return the recorded status.

    The status is 'success' only without an error and with matching counts. If
    there is no 'running' row (for example, only the audit task was rerun), a new
    row is added so that earlier history is not overwritten.
    """
    if error_message is None and (
        expected_rows is None or expected_rows != loaded_rows
    ):
        error_message = (
            f"Row count mismatch: expected={expected_rows}, "
            f"loaded={loaded_rows}."
        )

    status = "success" if error_message is None else "failed"
    result = (
        batch_id,
        bronze_ingested_at,
        expected_rows,
        loaded_rows,
        status,
        error_message,
    )
    target = (layer, table_name, source_date, run_id)

    with _cursor() as cursor:
        cursor.execute(
            """
            UPDATE control.load_audit
            SET batch_id = %s, bronze_ingested_at = %s, expected_rows = %s,
                loaded_rows = %s, status = %s, error_message = %s,
                finished_at = now()
            WHERE layer = %s AND table_name = %s AND source_date = %s
              AND run_id = %s AND status = 'running'
            """,
            result + target,
        )
        if cursor.rowcount == 0:
            cursor.execute(
                """
                INSERT INTO control.load_audit
                    (batch_id, bronze_ingested_at, expected_rows, loaded_rows,
                     status, error_message, layer, table_name, source_date,
                     run_id, finished_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
                """,
                result + target,
            )

    return status


def _missing_day_before(source_date: date, bronze_dates: set[date]) -> date | None:
    """Return the previous day if Bronze skipped it, or None.

    It counts as skipped only when its month was already started, so jumping to a
    new month (August to November) is allowed.
    """
    # shortcut: a whole month left out is not noticed, add the planned date range
    # when the full backfill is scheduled.
    previous = source_date - timedelta(days=1)
    month_started = any(
        day < previous and (day.year, day.month) == (previous.year, previous.month)
        for day in bronze_dates
    )
    return previous if month_started and previous not in bronze_dates else None


def next_silver_date() -> date | None:
    """Return the oldest Bronze date that is not complete in Silver.

    Dates are built strictly in order. If the oldest unfinished date has no
    usable Bronze data, None is returned, so later dates wait for it. If a day
    before it was never loaded, an error is raised. A 'running' date is returned:
    transform allows one run at a time, so it belongs to an attempt that crashed.
    """
    with _cursor() as cursor:
        cursor.execute(
            """
            SELECT source_date, status
            FROM control.silver_date_status
            ORDER BY source_date
            """
        )
        rows = cursor.fetchall()

    unfinished = [row for row in rows if row[1] != "complete"]
    if not unfinished:
        return None

    source_date, status = unfinished[0]
    missing = _missing_day_before(source_date, {row[0] for row in rows})
    if missing:
        raise RuntimeError(
            f"Bronze has no load for {missing}. "
            f"Load it with ingest_ga before building {source_date}."
        )
    return None if status == "bronze_not_ready" else source_date


def audited_bronze_version(source_date: date) -> datetime:
    """Return the load time of the Bronze version that passed its audit."""
    with _cursor() as cursor:
        cursor.execute(
            """
            SELECT status, bronze_ingested_at
            FROM control.silver_date_status
            WHERE source_date = %s
            """,
            (source_date,),
        )
        row = cursor.fetchone()

    if row is None or row[0] == "bronze_not_ready":
        raise RuntimeError(f"Bronze has no successful audit for {source_date}.")
    return row[1]
