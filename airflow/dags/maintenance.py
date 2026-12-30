from datetime import datetime, timedelta, timezone

from airflow.sdk import dag, get_current_context, task

from control.alerts import log_failure
from control.load_audit import all_dates_complete
from ingestion import bronze_cleanup
from ingestion.ga_bronze import get_bronze_table
from transformation.layers import clean_lake


# Time travel stays possible for this long.
KEEP_VERSIONS = timedelta(days=7)


def _oldest_version_to_keep() -> datetime:
    """Count back from the planned time of the run, not from the current time."""
    return get_current_context()["dag_run"].run_after - KEEP_VERSIONS


@dag(
    dag_id="maintenance",
    description="Weekly cleanup: merge small files and remove old versions and unused files.",
    start_date=datetime(2016, 8, 1, tzinfo=timezone.utc),
    # Sunday at 02:00 UTC.
    schedule="0 2 * * 0",
    catchup=False,
    max_active_runs=1,
    max_active_tasks=1,
    default_args={
        "owner": "data-engineering",
        "on_failure_callback": log_failure,
        "retries": 2,
        "retry_delay": timedelta(minutes=5),
        "execution_timeout": timedelta(minutes=45),
    },
    tags=["google-analytics", "maintenance", "iceberg", "ducklake"],
)
def maintenance():

    # short_circuit: during a load or after a failed one, skip this week.
    @task.short_circuit
    def check_no_load_is_open() -> bool:
        """Continue only when every date is complete in all layers."""
        return all_dates_complete()

    @task
    def merge_bronze_files():
        """Merge the daily Iceberg files into about three files per month."""
        bronze_cleanup.merge_small_files(get_bronze_table())

    @task
    def remove_old_bronze_versions():
        """Remove Iceberg versions older than 7 days, then the files only they used."""
        table = get_bronze_table()
        bronze_cleanup.expire_versions(table, _oldest_version_to_keep())
        bronze_cleanup.delete_unused_files(table)

    @task
    def clean_silver_and_gold():
        """Do the same for DuckLake, and fail if any table changed."""
        clean_lake(_oldest_version_to_keep())

    (
        check_no_load_is_open()
        >> merge_bronze_files()
        >> remove_old_bronze_versions()
        >> clean_silver_and_gold()
    )


maintenance()
