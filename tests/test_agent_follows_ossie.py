"""Proof that the AI analyst follows the Ossie file: change one metric in a copy, get another number.

Needs the running containers, but no AI. Run from the repository root:
    uv run --no-project --env-file .env --with pytest --with duckdb==1.5.2 \
        --with pyyaml --with pydantic pytest tests/test_agent_follows_ossie.py
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MODEL = Path("semantic/ga_analytics.ossie.yaml")

if "AI_READER_DB_PASSWORD" not in os.environ:
    pytest.skip("needs the running containers and .env", allow_module_level=True)

# Visits with an order become orders. Some visits have several orders, so the rate goes up.
OLD_TEXT, NEW_TEXT = "Share of visits with at least one order.", "Orders per visit."
OLD_SQL = """COUNT(CASE WHEN fct_sessions.transactions >= 1 THEN fct_sessions.session_key
        END)"""
NEW_SQL = "SUM(fct_sessions.transactions)"

ASK = """
import json, sys
sys.path[:0] = ["agent", "src"]
import prompt, tools
def february(metric):
    return tools.query_metric([metric], "last_month")
answer = february("conversion_rate")
print(json.dumps({
    "rate": answer["rows"][0]["conversion_rate"],
    "exact": tools.RESULTS[answer["result_id"]]["data"][0]["conversion_rate"],
    "version": tools.RESULTS[answer["result_id"]]["model_version"],
    "told": prompt.instructions(),
    **{name: tools.RESULTS[february(name)["result_id"]]["data"][0][name]
       for name in ("orders", "buying_sessions", "sessions", "bounce_rate")},
}))
"""


def ask(folder: Path) -> dict:
    """Ask for February in a fresh program, so nothing is remembered from another file."""
    done = subprocess.run(
        [sys.executable, "-c", ASK], cwd=folder, capture_output=True, text=True, check=True
    )
    return json.loads(done.stdout)


def test_a_metric_changed_only_in_ossie_changes_the_answer(tmp_path):
    for folder in ("agent", "src", "semantic"):
        shutil.copytree(ROOT / folder, tmp_path / folder, ignore=shutil.ignore_patterns("data"))
    text = (tmp_path / MODEL).read_text(encoding="utf-8")
    start = text.index("  - name: conversion_rate\n")
    end = text.index("\n  - name:", start)
    metric = text[start:end]
    assert OLD_TEXT in metric and OLD_SQL in metric
    metric = metric.replace(OLD_TEXT, NEW_TEXT).replace(OLD_SQL, NEW_SQL)
    (tmp_path / MODEL).write_text(text[:start] + metric + text[end:], encoding="utf-8")

    before, after = ask(ROOT), ask(tmp_path)

    # The same data, and the numbers that each formula must give.
    assert before["exact"] == pytest.approx(before["buying_sessions"] / before["sessions"])
    assert after["exact"] == pytest.approx(before["orders"] / before["sessions"])
    assert (before["rate"], after["rate"]) == ("1.14%", "1.18%")
    # The AI is told the new meaning, and the answer shows another version of the model.
    assert OLD_TEXT in before["told"] and NEW_TEXT in after["told"]
    assert before["version"] != after["version"]
    # Every other metric stays as it was.
    assert after["bounce_rate"] == before["bounce_rate"]
