"""Alert when an Airflow task has failed for good, after all its retries."""

import logging

logger = logging.getLogger(__name__)


def log_failure(context: dict) -> None:
    """Write one clear line: which DAG, which task, which day, and why."""
    task = context["task_instance"]
    # Only ingest_ga runs for one day. The other DAGs have no logical date.
    day = context.get("logical_date")
    logger.error(
        "ALERT: %s.%s failed for %s: %s",
        task.dag_id,
        task.task_id,
        f"{day:%Y-%m-%d}" if day else f"run {task.run_id}",
        context.get("exception"),
    )
