from datetime import datetime, timedelta, timezone

from airflow.sdk import Asset, dag, get_current_context, task
from airflow.sdk.exceptions import AirflowFailException

from control.alerts import log_failure
from control.load_audit import finish_load, start_load
from ingestion.ga_bronze import (
    TABLE_NAME,
    check_source,
    load_day,
    read_bronze_state,
)


BRONZE_ASSET = Asset("iceberg://ga_raw/ga_sessions")


def _run_details():
    """Return the source date and run ID of the current DAG run."""
    context = get_current_context()
    return context["logical_date"].date(), context["run_id"]


@dag(
    dag_id="ingest_ga",
    description="Manually ingest specified Google Analytics dates into Bronze Iceberg.",
    start_date=datetime(2016, 8, 1, tzinfo=timezone.utc),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    max_active_tasks=1,
    default_args={
        "owner": "data-engineering",
        "on_failure_callback": log_failure,
        "retries": 2,
        "retry_delay": timedelta(minutes=5),
        "execution_timeout": timedelta(minutes=30),
    },
    tags=["google-analytics", "bronze", "iceberg"],
)
def ingest_ga():

    @task
    def extract():
        """Open the audit row, then check the source table and its row count."""
        source_date, run_id = _run_details()
        start_load("bronze", TABLE_NAME, source_date, run_id)
        return check_source(source_date)

    @task
    def load(expected_rows: int):
        """Copy the day from BigQuery and replace it in Iceberg."""
        source_date, _ = _run_details()
        return load_day(source_date, expected_rows)

    # all_done: this task also runs after a failure, so failures are recorded.
    # Only this task updates the asset, so downstream sees audited data only.
    @task(trigger_rule="all_done", outlets=[BRONZE_ASSET])
    def audit(expected_rows: int | None, copied_rows: int | None):
        """Count the rows in Iceberg, record the result, fail on a problem."""
        source_date, run_id = _run_details()

        bronze = {}
        error_message = None

        if expected_rows is None:
            error_message = "Task 'extract' failed; see its Airflow log."
        elif copied_rows is None:
            error_message = "Task 'load' failed; see its Airflow log."
        else:
            bronze = read_bronze_state(source_date)

        status = finish_load(
            "bronze",
            TABLE_NAME,
            source_date,
            run_id,
            expected_rows=expected_rows,
            loaded_rows=bronze.get("loaded_rows"),
            batch_id=bronze.get("batch_id"),
            bronze_ingested_at=bronze.get("ingested_at"),
            error_message=error_message,
        )

        if status != "success":
            # Retrying the audit cannot repair the load, so fail immediately.
            raise AirflowFailException(
                error_message
                or f"Bronze row count mismatch for {source_date}: "
                f"expected={expected_rows}, loaded={bronze['loaded_rows']}."
            )

    expected_rows = extract()
    audit(expected_rows, load(expected_rows))


ingest_ga()
