
from datetime import date, datetime, timedelta, timezone

from airflow.sdk import Asset, dag, get_current_context, task

from ingestion.ga_bronze import ingest_day


BRONZE_ASSET = Asset("iceberg://ga_raw/ga_sessions")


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
        "retries": 2,
        "retry_delay": timedelta(minutes=5),
    },
    tags=["google-analytics", "bronze", "iceberg"],
)
def ingest_ga():

    @task(outlets=[BRONZE_ASSET])
    def ingest_daily_source():
        context = get_current_context()
        logical_date = context["logical_date"]
        source_date = logical_date.date()

        if not date(2016, 8, 1) <= source_date <= date(2017, 8, 1):
            raise ValueError(
                f"Logical date {source_date} is outside the "
                "available Google Analytics source range."
            )

        result = ingest_day(source_date)

        print("Bronze ingestion result:", result)

        return result

    ingest_daily_source()


ingest_ga()
