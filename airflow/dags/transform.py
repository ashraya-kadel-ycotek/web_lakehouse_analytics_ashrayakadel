from datetime import date, datetime, timedelta, timezone

from airflow.providers.standard.operators.trigger_dagrun import TriggerDagRunOperator
from airflow.sdk import Asset, dag, get_current_context, task
from airflow.sdk.exceptions import AirflowFailException

from control.load_audit import next_silver_date
from transformation.silver import (
    SilverTestFailure,
    audit_silver_date,
    build_silver_date,
    test_silver_date,
)


# The same asset that ingest_ga updates after a successful audit.
BRONZE_ASSET = Asset("iceberg://ga_raw/ga_sessions")


@dag(
    dag_id="transform",
    description="Build, test and audit the oldest date that is not complete in Silver.",
    start_date=datetime(2016, 8, 1, tzinfo=timezone.utc),
    schedule=[BRONZE_ASSET],
    catchup=False,
    # One date at a time, so two builds can never write the same table.
    max_active_runs=1,
    max_active_tasks=1,
    default_args={
        "owner": "data-engineering",
        "retries": 2,
        "retry_delay": timedelta(minutes=5),
        "execution_timeout": timedelta(minutes=45),
    },
    tags=["google-analytics", "silver", "ducklake"],
)
def transform():

    # short_circuit: with no date to build, every later task is skipped.
    @task.short_circuit
    def find_date() -> str | None:
        """Pick the oldest unfinished date. A failed date blocks all later ones."""
        source_date = next_silver_date()
        return source_date and source_date.isoformat()

    @task
    def build(source_date: str):
        """Open the audit rows, then replace the date in the Silver tables."""
        run_id = get_current_context()["run_id"]
        return build_silver_date(date.fromisoformat(source_date), run_id)

    @task
    def test(source_date: str):
        """Run the dbt tests on the date."""
        try:
            test_silver_date(date.fromisoformat(source_date))
        except SilverTestFailure as error:
            # Retrying cannot repair the data, so fail immediately.
            raise AirflowFailException(str(error)) from error
        return "passed"

    # This task also runs after a failure, so failures are recorded. It is only
    # skipped when there was no date to build.
    @task(trigger_rule="all_done_min_one_success")
    def audit(source_date: str, bronze_version: datetime | None, tested: str | None):
        """Compare row counts with Bronze, record the result, fail on a problem."""
        error_message = None
        if bronze_version is None:
            error_message = "Task 'build' failed; see its Airflow log."
        elif tested is None:
            error_message = "Task 'test' failed; see its Airflow log."

        error_message = audit_silver_date(
            date.fromisoformat(source_date),
            get_current_context()["run_id"],
            bronze_version,
            error_message,
        )
        if error_message:
            # Retrying the audit cannot repair the data, so fail immediately.
            raise AirflowFailException(error_message)

    # Reached only when the audit passed, so a failed date stops the chain here.
    @task.short_circuit
    def more_dates() -> bool:
        """Check whether another date is waiting."""
        return next_silver_date() is not None

    build_next_date = TriggerDagRunOperator(
        task_id="build_next_date", trigger_dag_id="transform"
    )

    source_date = find_date()
    bronze_version = build(source_date)
    tested = test(source_date)
    bronze_version >> tested
    audit(source_date, bronze_version, tested) >> more_dates() >> build_next_date


transform()
