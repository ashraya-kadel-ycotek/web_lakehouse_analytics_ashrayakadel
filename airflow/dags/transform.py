from datetime import date, datetime, timedelta, timezone

from airflow.sdk import Asset, TaskGroup, dag, get_current_context, task
from airflow.sdk.exceptions import AirflowFailException

from control.alerts import log_failure
from control.load_audit import dates_to_build
from transformation.layers import (
    DataTestFailure,
    audit_layer,
    build_models,
    start_layer,
    test_layer,
)


# The same asset that ingest_ga updates after a successful audit.
BRONZE_ASSET = Asset("iceberg://ga_raw/ga_sessions")
# Updated after a successful Gold audit; publish waits for it.
GOLD_ASSET = Asset("ducklake://lake/gold")


def _bronze_versions(dates: dict[str, str]) -> dict[date, datetime]:
    """Turn the text passed between tasks back into dates and load times."""
    return {
        date.fromisoformat(source_date): datetime.fromisoformat(version)
        for source_date, version in dates.items()
    }


@dag(
    dag_id="transform",
    description="Build every Bronze date that is not yet complete: Silver, then Gold.",
    start_date=datetime(2016, 8, 1, tzinfo=timezone.utc),
    schedule=[BRONZE_ASSET],
    catchup=False,
    # One run at a time, so two builds can never write the same table. A run that
    # finds nothing left to build skips its other tasks.
    max_active_runs=1,
    max_active_tasks=1,
    default_args={
        "owner": "data-engineering",
        "on_failure_callback": log_failure,
        "retries": 2,
        "retry_delay": timedelta(minutes=5),
        "execution_timeout": timedelta(minutes=45),
    },
    tags=["google-analytics", "silver", "gold", "ducklake"],
)
def transform():

    # short_circuit: with no date to build, every later task is skipped.
    @task.short_circuit
    def find_dates() -> dict[str, str]:
        """Find all waiting dates, oldest first, with their Bronze versions."""
        return {
            source_date.isoformat(): version.isoformat()
            for source_date, version in dates_to_build().items()
        }

    @task
    def build_silver(dates: dict[str, str]):
        """Open the Silver audit rows, then replace the dates in Silver."""
        days = list(_bronze_versions(dates))
        start_layer("silver", days, get_current_context()["run_id"])
        build_models("silver", days)

    @task
    def load_dimensions(dates: dict[str, str]):
        """Open the Gold audit rows, then rebuild the 8 dimensions."""
        days = list(_bronze_versions(dates))
        start_layer("gold", days, get_current_context()["run_id"])
        build_models("gold/dimensions", days)

    @task
    def load_facts(dates: dict[str, str]):
        """Replace the dates in the 4 facts, sessions first."""
        build_models("gold/facts", list(_bronze_versions(dates)))

    @task
    def load_aggregates(dates: dict[str, str]):
        """Replace the dates in the 3 daily aggregates, from the facts."""
        build_models("gold/aggregates", list(_bronze_versions(dates)))

    @task
    def test(layer: str, dates: dict[str, str]):
        """Run the layer's dbt tests on the dates."""
        try:
            test_layer(layer, list(_bronze_versions(dates)))
        except DataTestFailure as error:
            # Retrying cannot repair the data, so fail immediately.
            raise AirflowFailException(str(error)) from error
        return "passed"

    # This task also runs after a failure, so failures are recorded. It is only
    # skipped when there was no date to build.
    @task(trigger_rule="all_done_min_one_success")
    def audit(layer: str, dates: dict[str, str], tested: str | None):
        """Compare row counts with the layer below, record the result, fail on a problem."""
        error_message = audit_layer(
            layer,
            _bronze_versions(dates),
            get_current_context()["run_id"],
            None if tested else "An earlier task did not succeed; see the Airflow run.",
        )
        if error_message:
            # Retrying the audit cannot repair the data, so fail immediately.
            raise AirflowFailException(error_message)

    dates = find_dates()

    # Groups only tidy the Airflow page. prefix_group_id=False keeps the task names
    # short, so the history of earlier runs stays connected.
    with TaskGroup("silver", prefix_group_id=False) as silver:
        tested = test.override(task_id="test_silver")("silver", dates)
        audited = audit.override(task_id="audit_silver")("silver", dates, tested)
        build_silver(dates) >> tested >> audited

    with TaskGroup("gold", prefix_group_id=False) as gold:
        with TaskGroup("load_star_schema", prefix_group_id=False) as load:
            load_dimensions(dates) >> load_facts(dates) >> load_aggregates(dates)
        tested = test.override(task_id="test_gold")("gold", dates)
        audited = audit.override(task_id="audit_gold", outlets=[GOLD_ASSET])(
            "gold", dates, tested
        )
        load >> tested >> audited

    dates >> silver >> gold


transform()
