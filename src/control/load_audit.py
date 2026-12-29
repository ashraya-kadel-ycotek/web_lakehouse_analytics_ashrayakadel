"""Record load attempts in control.load_audit (PostgreSQL).

One row is one attempt to load one table for one source date. A new attempt adds
a row, so the history of failures and reruns is kept.
"""

from __future__ import annotations

import logging
import os
from contextlib import contextmanager
from datetime import date, datetime, timedelta

import psycopg2

logger = logging.getLogger(__name__)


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


def dates_to_build() -> dict[date, datetime]:
    """Return every Bronze date that is not complete in Silver and Gold, oldest
    first, with the load time of its Bronze version.

    Dates are built strictly in order. The list stops at the first day that failed
    in Bronze or was never loaded; later days stay in Bronze and wait. A 'running'
    date is included: transform allows one run at a time, so it belongs to an
    attempt that crashed.
    """
    with _cursor() as cursor:
        cursor.execute(
            """
            SELECT source_date, status, bronze_ingested_at
            FROM control.date_status
            ORDER BY source_date
            """
        )
        rows = cursor.fetchall()

    dates = {}
    # Nothing is known about days before the first loaded one.
    expected = rows[0][0] if rows else None
    for source_date, status, bronze_version in rows:
        if source_date != expected or status == "bronze_not_ready":
            logger.warning(
                "Waiting for Bronze to load %s. Later days are not built until then.",
                expected,
            )
            break
        if status != "complete":
            dates[source_date] = bronze_version
        expected = source_date + timedelta(days=1)
    return dates


def all_dates_complete() -> bool:
    """Return True when every loaded date is complete, so nothing is being loaded."""
    with _cursor() as cursor:
        cursor.execute(
            "SELECT coalesce(bool_and(status = 'complete'), false) FROM control.date_status"
        )
        return cursor.fetchone()[0]
