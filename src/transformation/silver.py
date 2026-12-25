"""Build, test and audit Silver for one date with dbt."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import tempfile
from datetime import date, datetime
from pathlib import Path

from control.load_audit import (
    audited_bronze_version,
    finish_load,
    start_load,
)

logger = logging.getLogger(__name__)

DBT = "/home/airflow/dbt-venv/bin/dbt"
DBT_PROJECT_DIR = "/opt/airflow/dbt"
DBT_TIMEOUT_SECONDS = 20 * 60

SILVER_TABLES = ("slv_sessions", "slv_hits", "slv_hit_products")


class SilverTestFailure(RuntimeError):
    """The data broke a rule, so trying again would give the same result."""


def _run_dbt(arguments: list[str], source_date: date) -> str:
    """Run one dbt command for one date and return its output."""
    with tempfile.TemporaryDirectory() as target_dir:
        result = subprocess.run(
            [
                DBT,
                *arguments,
                "--vars",
                json.dumps({"source_date": source_date.isoformat()}),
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
            raise SilverTestFailure(f"Failed tests: {', '.join(failed_tests)}")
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


def build_silver_date(source_date: date, run_id: str) -> datetime:
    """Replace one date in the three Silver tables; return its Bronze version."""
    bronze_version = audited_bronze_version(source_date)

    for table_name in SILVER_TABLES:
        start_load("silver", table_name, source_date, run_id)

    _run_dbt(["run", "--select", "path:models/silver"], source_date)
    return bronze_version


def test_silver_date(source_date: date) -> None:
    """Run every Silver test for one date; raise if one fails."""
    _run_dbt(["test", "--select", "path:models/silver"], source_date)


def read_row_counts(source_date: date) -> dict[str, dict]:
    """Return expected and loaded rows and the Bronze version, per table."""
    output = _run_dbt(
        ["--quiet", "run-operation", "silver_row_counts"], source_date
    )
    line = next(
        line for line in output.splitlines() if line.startswith("ROW_COUNTS=")
    )
    return json.loads(line.removeprefix("ROW_COUNTS="))


def audit_silver_date(
    source_date: date,
    run_id: str,
    bronze_version: datetime | None,
    error_message: str | None,
) -> str | None:
    """Record the result for each table; return the problem, or None if it passed."""
    counts = {} if error_message else read_row_counts(source_date)

    for row in counts.values():
        if (
            row["bronze_versions"] != 1
            or datetime.fromisoformat(row["bronze_ingested_at"]) != bronze_version
        ):
            error_message = (
                "Bronze changed during the build: expected version "
                f"{bronze_version}, found {row['bronze_ingested_at']}."
            )

    statuses = []
    for table_name in SILVER_TABLES:
        row = counts.get(table_name, {})
        statuses.append(
            finish_load(
                "silver",
                table_name,
                source_date,
                run_id,
                expected_rows=row.get("expected_rows"),
                loaded_rows=row.get("loaded_rows"),
                batch_id=row.get("batch_id"),
                bronze_ingested_at=bronze_version,
                error_message=error_message,
            )
        )

    if error_message is None and set(statuses) != {"success"}:
        error_message = f"Row counts do not match for {source_date}."
    return error_message
