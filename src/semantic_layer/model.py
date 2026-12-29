"""Read the Ossie model, check it against our own rules and build metric queries."""

from __future__ import annotations

import logging
import re
import subprocess
from pathlib import Path

import yaml

logger = logging.getLogger(__name__)

MODEL_FILE = Path(__file__).resolve().parents[2] / "semantic" / "ga_analytics.ossie.yaml"

# The official validator, as installed in the Airflow image.
OFFICIAL_CHECK = (
    "/home/airflow/ossie-venv/bin/python",
    "/home/airflow/ossie/validation/validate.py",
)

# 6 million detail rows that no metric uses, and the dimension only they link to.
# The AI analyst can still query them in Gold.
NOT_PUBLISHED = {"fct_hits", "fct_product_events", "dim_ecommerce_action"}

SQL_COLUMN = re.compile(r"\b([a-z_]+)\.([a-z_]+)\b")
DAX_COLUMN = re.compile(r"\b([a-z_]+)\[([a-z_]+)\]")


def load_model(path: Path = MODEL_FILE) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def columns(model: dict) -> dict[str, dict[str, str]]:
    """Return the data type of every column, per table."""
    return {
        table["name"]: {field["name"]: field["datatype"] for field in table["fields"]}
        for table in model["datasets"]
    }


def published_tables(model: dict) -> list[str]:
    """Return the tables that go to PostgreSQL and Power BI."""
    return [t["name"] for t in model["datasets"] if t["name"] not in NOT_PUBLISHED]


def check_model_file(official_check: tuple[str, ...] = OFFICIAL_CHECK) -> None:
    """Run the official Ossie check and our own rules; raise on any problem."""
    result = subprocess.run(
        [*official_check, str(MODEL_FILE)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    logger.info(result.stdout.strip())
    # A wrong column name is only a warning there, and the file still passes.
    if result.returncode != 0 or "Warning" in result.stdout:
        raise ValueError(f"The official check found problems.\n{result.stdout}")

    problems = find_problems(load_model())
    if problems:
        raise ValueError("\n".join(problems))
    logger.info("Our own rules PASSED.")


def dax(metric: dict) -> str | None:
    """Return the DAX form of a metric."""
    for form in metric["expression"].get("nonportable_dialects", []):
        if form["dialect"] == "DAX":
            return form["expression"]
    return None


def find_problems(model: dict) -> list[str]:
    """Check what the official validator accepts, but Power BI or the AI cannot use."""
    known = {
        (table, column) for table, fields in columns(model).items() for column in fields
    }
    problems = []

    for table in model["datasets"]:
        for item in [table, *table["fields"]]:
            if not item.get("description"):
                problems.append(f"{table['name']}: {item['name']} has no description.")

    for metric in model["metrics"]:
        name = metric["name"]
        sql = metric["expression"].get("sql")
        if not metric.get("description"):
            problems.append(f"Metric {name} has no description.")
        if not metric.get("ai_context", {}).get("synonyms"):
            problems.append(f"Metric {name} has no synonyms for the AI.")
        if not sql or not dax(metric):
            problems.append(f"Metric {name} needs an SQL and a DAX form.")
            continue

        used_in_sql = set(SQL_COLUMN.findall(sql))
        used_in_dax = set(DAX_COLUMN.findall(dax(metric)))
        for table, column in sorted((used_in_sql | used_in_dax) - known):
            problems.append(f"Metric {name} uses {table}.{column}, which does not exist.")
        # Dates are compared differently in the two languages, so only facts count.
        if {t for t, _ in used_in_sql if t != "dim_date"} != {
            t for t, _ in used_in_dax if t != "dim_date"
        }:
            problems.append(f"Metric {name} uses different tables in SQL and DAX.")
    return problems


def metric_query(model: dict, name: str) -> str:
    """Build the query of a metric on Gold.

    A metric with a window function compares months, so it is grouped by month.
    """
    sql = next(m for m in model["metrics"] if m["name"] == name)["expression"]["sql"]
    tables = [table for table, _ in SQL_COLUMN.findall(sql)]
    base = next(table for table in tables if not table.startswith("dim_"))

    query = f"select {sql} as {name} from lake.gold.{base} as {base}"
    for link in model["relationships"]:
        if link["from"] == base and link["to"] in tables:
            dimension = link["to"]
            pairs = zip(link["from_columns"], link["to_columns"], strict=True)
            on = " and ".join(f"{base}.{a} = {dimension}.{b}" for a, b in pairs)
            query += f" join lake.gold.{dimension} as {dimension} on {on}"
    if " OVER " in sql:
        query += " group by dim_date.year, dim_date.month"
        query += " order by dim_date.year, dim_date.month"
    return query
