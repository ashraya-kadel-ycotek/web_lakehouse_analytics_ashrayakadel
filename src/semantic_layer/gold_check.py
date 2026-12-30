"""Check the Ossie model against the real Gold tables.

Run in the Airflow container:
    docker exec -w /opt/airflow web-analytics-airflow-scheduler \
        python -m semantic_layer.gold_check
"""

import logging

from semantic_layer.model import columns, load_model, metric_query
from transformation.layers import run_operation


def check_model_against_gold() -> str:
    """Fail if a column is missing or a metric does not run; return the results."""
    model = load_model()
    arguments = {
        "columns": columns(model),
        "metric_queries": {
            metric["name"]: metric_query(model, metric["name"])
            for metric in model["metrics"]
        },
    }
    return run_operation("check_semantic_model", arguments)


if __name__ == "__main__":
    # Shows the output of dbt, and with it the reason of a failure.
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    check_model_against_gold()
