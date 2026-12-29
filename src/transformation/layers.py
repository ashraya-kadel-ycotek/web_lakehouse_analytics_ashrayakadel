"""Build, test and audit the waiting dates of a layer (Silver or Gold) with dbt."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import tempfile
from datetime import date, datetime
from pathlib import Path

from control.load_audit import finish_load, start_load

logger = logging.getLogger(__name__)

DBT = "/home/airflow/dbt-venv/bin/dbt"
DBT_PROJECT_DIR = "/opt/airflow/dbt"
DBT_TIMEOUT_SECONDS = 20 * 60

# Gold dimensions have no rows per date, so only the facts are counted. The dbt
# tests check the dimensions and aggregates.
AUDITED_TABLES = {
    "silver": ("slv_sessions", "slv_hits", "slv_hit_products"),
    "gold": ("fct_sessions", "fct_hits", "fct_product_events", "fct_transactions"),
}


class DataTestFailure(RuntimeError):
    """The data broke a rule, so trying again would give the same result."""


def _run_dbt(arguments: list[str], dates: list[date]) -> str:
    """Run one dbt command for the given dates and return its output."""
    with tempfile.TemporaryDirectory() as target_dir:
        result = subprocess.run(
            [
                DBT,
                *arguments,
                "--vars",
                json.dumps({"source_dates": [day.isoformat() for day in dates]}),
            ],
            cwd=DBT_PROJECT_DIR,
            env={
                **os.environ,
                "DBT_PROFILES_DIR": DBT_PROJECT_DIR,
                "DBT_TARGET_PATH": target_dir,
                "DBT_LOG_PATH": target_dir,
                "DBT_SEND_ANONYMOUS_USAGE_STATS": "false",
                "DBT_USE_COLORS": "false",
            },
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=DBT_TIMEOUT_SECONDS,
        )
        failed_tests, errors = _failed_nodes(Path(target_dir))

    logger.info("dbt %s:\n%s", " ".join(arguments), result.stdout)

    if result.returncode != 0:
        if failed_tests and not errors:
            raise DataTestFailure(f"Failed tests: {', '.join(failed_tests)}")
        raise RuntimeError(
            f"dbt {arguments[0]} failed: "
            f"{', '.join(errors) or 'see the Airflow log'}"
        )
    return result.stdout


def _failed_nodes(target_dir: Path) -> tuple[list[str], list[str]]:
    """Return the names of tests that failed and of nodes that hit an error."""
    results_file = target_dir / "run_results.json"
    if not results_file.exists():
        return [], []

    failed_tests, errors = [], []
    for result in json.loads(results_file.read_text())["results"]:
        name = result["unique_id"].split(".")[2]
        if result["status"] == "fail":
            failed_tests.append(name)
        elif result["status"] == "error":
            errors.append(name)
    return failed_tests, errors


def start_layer(layer: str, dates: list[date], run_id: str) -> None:
    """Open the audit rows of a layer: one per table and date."""
    for source_date in dates:
        for table_name in AUDITED_TABLES[layer]:
            start_load(layer, table_name, source_date, run_id)


def build_models(folder: str, dates: list[date]) -> None:
    """Build the models in one folder of dbt/models for the dates."""
    _run_dbt(["run", "--select", f"path:models/{folder}"], dates)


def test_layer(layer: str, dates: list[date]) -> None:
    """Run every test of a layer for the dates; raise if one fails."""
    _run_dbt(
        [
            "test",
            "--select",
            f"path:models/{layer}",
            # Otherwise the Silver step would also run the Gold tests that read
            # Silver, before Gold is built.
            "--indirect-selection",
            "buildable",
        ],
        dates,
    )


def run_operation(macro: str, arguments: dict) -> str:
    """Run a dbt macro that is not about single dates and return its output."""
    return _run_dbt(
        ["--quiet", "run-operation", macro, "--args", json.dumps(arguments)], []
    )


def clean_lake(older_than: datetime) -> None:
    """Merge small Silver and Gold files and remove versions older than a time."""
    run_operation("clean_lake", {"older_than": older_than.isoformat(sep=" ")})


def read_row_counts(layer: str, dates: list[date]) -> dict[tuple[str, str], dict]:
    """Return expected and loaded rows and the Bronze version, per date and table."""
    output = _run_dbt(["--quiet", "run-operation", f"{layer}_row_counts"], dates)
    line = next(
        line for line in output.splitlines() if line.startswith("ROW_COUNTS=")
    )
    rows = json.loads(line.removeprefix("ROW_COUNTS="))
    return {(row["source_date"], row["table_name"]): row for row in rows}


def audit_layer(
    layer: str,
    bronze_versions: dict[date, datetime],
    run_id: str,
    error_message: str | None,
) -> str | None:
    """Record the result for each date and table; return the first problem, or None.

    A problem on one date also fails every later date, so no date can be complete
    while an earlier one is not.
    """
    counts = {} if error_message else read_row_counts(layer, list(bronze_versions))

    for source_date, bronze_version in sorted(bronze_versions.items()):
        rows = {
            table_name: counts.get((source_date.isoformat(), table_name), {})
            for table_name in AUDITED_TABLES[layer]
        }
        if error_message is None and any(
            row.get("bronze_versions") != 1
            or datetime.fromisoformat(row["bronze_ingested_at"]) != bronze_version
            for row in rows.values()
        ):
            error_message = (
                f"{source_date} was not built from Bronze version {bronze_version}."
            )

        statuses = {
            finish_load(
                layer,
                table_name,
                source_date,
                run_id,
                expected_rows=row.get("expected_rows"),
                loaded_rows=row.get("loaded_rows"),
                batch_id=row.get("batch_id"),
                bronze_ingested_at=bronze_version,
                error_message=error_message,
            )
            for table_name, row in rows.items()
        }
        if error_message is None and statuses != {"success"}:
            error_message = f"Row counts do not match for {source_date}."
    return error_message
