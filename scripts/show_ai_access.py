"""Show what the AI analyst may and may not do with the data. Nothing can be changed.

It uses the same connection as the analyst, tries each action, and prints the result as
Markdown. Run from the repository root, with the containers running:

    uv run --no-project --env-file .env --with duckdb==1.5.2 python scripts/show_ai_access.py
"""

import os
import sys
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))

import gold  # noqa: E402

GOLD_FOLDER = f"s3://{os.environ['DUCKLAKE_BUCKET']}/lakehouse/gold"
TOTALS = "select round(sum(revenue), 2), sum(transactions), count(*) from lake.gold.fct_sessions"

# Action, SQL, and whether it must work.
ATTEMPTS = [
    ("Read Gold: revenue, orders, sessions", TOTALS, True),
    ("Read Silver", "select * from lake.silver.slv_sessions limit 1", False),
    ("Change the revenue", "update lake.gold.fct_sessions set revenue = 0", False),
    ("Delete all sessions", "delete from lake.gold.fct_sessions", False),
    ("Create a table", "create table lake.gold.test_table (a int)", False),
    ("Delete a table", "drop table lake.gold.dim_date", False),
    ("Write a file into the Gold folder", f"copy (select 1) to '{GOLD_FOLDER}/test.parquet'", False),
    ("Write a file on this computer", "copy (select 1) to '/tmp/test_file.csv'", False),
    ("Read a file of this computer", "select * from read_text('/etc/passwd')", False),
    ("Read a page on the internet", "select * from read_csv('https://example.com/a.csv')", False),
    ("Open another database", "attach '/tmp/test_file.db' as other", False),
    ("Switch the lock off", "set enable_external_access = true", False),
]


def attempt(db: duckdb.DuckDBPyConnection, sql: str) -> tuple[bool, str]:
    """Return whether the SQL worked, and its result or the reason it was stopped."""
    try:
        return True, ", ".join(f"{value:,}" for value in db.execute(sql).fetchone())
    except duckdb.Error as error:
        reason = str(error).splitlines()[0]
        for text, meaning in (
            ("read-only mode", "The connection is read-only"),
            ("403", "The storage user may not write"),
            ("file system operations are disabled", "Only files in the Gold folder are allowed"),
            ("has been locked", "The settings are locked"),
        ):
            if text in reason:
                return False, meaning
        return False, reason


def main() -> None:
    db = gold.connect()
    before = attempt(db, TOTALS)
    print("| The AI tries to | Result | Detail |\n|---|---|---|")
    wrong = 0
    for action, sql, must_work in ATTEMPTS:
        worked, detail = attempt(db, sql)
        wrong += worked != must_work
        print(f"| {action} | {'Works' if worked else 'Blocked'} | {detail} |")
    wrong += attempt(db, TOTALS) != before
    print(f"\n{len(ATTEMPTS)} actions tried, {wrong} with a wrong result. Gold is the same before and after.")
    if wrong:
        raise SystemExit("The access of the AI is not as expected.")


if __name__ == "__main__":
    main()
