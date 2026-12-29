"""Publish Gold to PostgreSQL: load next to the live tables, compare, then swap."""

from __future__ import annotations

import os

import psycopg2

from semantic_layer.model import load_model, metric_query, published_tables
from transformation.layers import run_operation


def load_new_tables() -> None:
    """Copy the tables from Gold as <table>_new. The live tables stay in use."""
    run_operation("load_new_tables", {"tables": published_tables(load_model())})


def compare_with_gold() -> None:
    """Fail if row counts or any metric differ between Gold and the new tables."""
    model = load_model()
    run_operation(
        "compare_new_tables",
        {
            "tables": published_tables(model),
            "metric_queries": {
                metric["name"]: metric_query(model, metric["name"])
                for metric in model["metrics"]
            },
        },
    )


def swap_tables() -> None:
    """Replace all live tables in one transaction, so readers never see a mix."""
    connection = psycopg2.connect(
        host=os.environ["SERVING_DB_HOST"],
        dbname=os.environ["SERVING_DB_NAME"],
        user=os.environ["SERVING_DB_USER"],
        password=os.environ["SERVING_DB_PASSWORD"],
        connect_timeout=10,
    )
    try:
        with connection, connection.cursor() as cursor:
            for table in published_tables(load_model()):
                cursor.execute(f"DROP TABLE IF EXISTS gold.{table}")
                cursor.execute(f"ALTER TABLE gold.{table}_new RENAME TO {table}")
    finally:
        connection.close()
