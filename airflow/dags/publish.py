from datetime import datetime, timedelta, timezone

from airflow.sdk import Asset, dag, task

from control.alerts import log_failure
from control.load_audit import all_dates_complete
from semantic_layer import publish as serving
from semantic_layer.gold_check import check_model_against_gold
from semantic_layer.model import check_model_file


# The same asset that transform updates after a successful Gold audit.
GOLD_ASSET = Asset("ducklake://lake/gold")


@dag(
    dag_id="publish",
    description="Check the Ossie model, then copy Gold to PostgreSQL for Power BI.",
    start_date=datetime(2016, 8, 1, tzinfo=timezone.utc),
    schedule=[GOLD_ASSET],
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
    tags=["google-analytics", "ossie", "postgresql", "power-bi"],
)
def publish():

    # short_circuit: Gold may hold untested data during a load or after a failed
    # one. The transform run that completes the dates starts publish again.
    @task.short_circuit
    def check_no_load_is_open() -> bool:
        """Continue only when every date is complete in all layers."""
        return all_dates_complete()

    @task
    def check_ossie_model():
        """Run the official Ossie check and our own rules, then compare with Gold."""
        check_model_file()
        check_model_against_gold()

    @task
    def load_new_tables():
        """Copy every table of the Ossie model to PostgreSQL, next to the live ones."""
        serving.load_new_tables()

    @task
    def compare_with_gold():
        """Compare the row count of every table and the result of every metric."""
        serving.compare_with_gold()

    @task
    def swap_tables():
        """Replace all live tables at once."""
        serving.swap_tables()

    (
        check_no_load_is_open()
        >> check_ossie_model()
        >> load_new_tables()
        >> compare_with_gold()
        >> swap_tables()
    )


publish()
