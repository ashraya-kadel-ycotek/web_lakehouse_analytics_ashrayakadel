"""Tests of the MCP server, as a real separate program. They need no AI, but the containers.

Run from the repository root:
    uv run --no-project --env-file .env --with pytest --with duckdb==1.5.2 --with pyyaml \
        --with "pydantic-ai-slim[groq,mcp]==2.85.0" pytest tests/test_agent_server.py
"""

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "agent"), str(ROOT / "src")]

if "AI_READER_DB_PASSWORD" not in os.environ:
    pytest.skip("needs the running containers and .env", allow_module_level=True)

from mcp import Client  # noqa: E402

import settings  # noqa: E402

SECRETS = [os.environ["AI_READER_DB_PASSWORD"], os.environ["AI_S3_SECRET_KEY"]]
REVENUE = {"metrics": ["total_revenue"], "period": "last_month", "compare_with": "previous_month"}


@pytest.fixture
def start(monkeypatch, tmp_path):
    """Return a function that starts the server, makes the calls, and gives answers and log."""
    monkeypatch.setenv("AI_LOG_FILE", str(tmp_path / "log.jsonl"))

    def run(*calls, **changes):
        for name, value in changes.items():
            monkeypatch.setenv(name, value)
        for name in settings.FOR_THE_SERVER:  # tool_server() takes them out, so restore them later
            if name in os.environ:
                monkeypatch.setenv(name, os.environ[name])
        program = settings.tool_server()

        async def talk():
            async with Client(program) as client:
                names = [tool.name for tool in (await client.list_tools()).tools]
                return names, [await client.call_tool(name, form) for name, form in calls]

        names, answers = asyncio.run(talk())
        log_file = tmp_path / "log.jsonl"
        lines = log_file.read_text().splitlines() if log_file.exists() else []
        return names, answers, [json.loads(line) for line in lines]

    return run


def words(answer) -> str:
    return " ".join(part.text for part in answer.content)


def content(answer) -> dict:
    assert not answer.is_error
    return json.loads(words(answer))


def test_the_server_has_the_five_tools_and_two_for_the_app(start):
    names, _, _ = start()
    assert names == [
        "list_metrics",
        "describe_dataset",
        "query_metric",
        "run_readonly_sql",
        "explain_result",
        "weekly_summary",
        "read_result",
    ]


def test_an_answer_through_the_server_and_its_log(start):
    _, (answer, origin, exact), log = start(
        ("query_metric", REVENUE),
        ("explain_result", {"result_id": "r1"}),
        ("read_result", {"result_id": "r1"}),
    )
    row = content(answer)["rows"][0]
    assert (row["total_revenue"], row["total_revenue_change"]) == ("$116,111.60", "+9.3%")
    assert "SUM(fct_sessions.revenue)" in content(origin)["sql"]
    assert content(exact)["data"][0]["total_revenue"] == 116111.6

    line = log[0]
    assert line["tool"] == "query_metric" and line["form"]["metrics"] == ["total_revenue"]
    assert line["rows"] == 1 and line["milliseconds"] > 0
    assert line["sql"] == content(origin)["sql"]


def test_tools_without_a_result_answer_and_are_logged_too(start):
    _, answers, log = start(
        ("list_metrics", {}),
        ("describe_dataset", {"table": "dim_channel", "column": "channel_grouping"}),
    )
    assert "total_revenue" in words(answers[0]) and "Referral" in words(answers[1])
    assert [line["tool"] for line in log] == ["list_metrics", "describe_dataset"]


def test_a_refusal_helps_the_ai_and_is_logged(start):
    _, (unknown, delete), log = start(
        ("query_metric", {"metrics": ["profit"], "period": "all"}),
        ("run_readonly_sql", {"sql": "delete from fct_sessions"}),
    )
    assert unknown.is_error and "There is no metric profit" in words(unknown)
    assert delete.is_error and "Only one SELECT is allowed" in words(delete)
    assert [bool(line.get("refused")) for line in log] == [True, True]


def test_a_form_that_does_not_fit_is_logged_too(start):
    _, answers, log = start(
        ("query_metric", {"metrics": ["orders"], "period": "yesterday"}),
        ("query_metric", {"period": "all"}),
        ("delete_everything", {}),
    )
    assert all(answer.is_error for answer in answers)
    assert "period" in words(answers[0]) and "metrics" in words(answers[1])
    assert [line["tool"] for line in log] == ["query_metric", "query_metric", "delete_everything"]
    assert log[0]["form"]["period"] == "yesterday" and all(line["refused"] for line in log)


def test_when_the_data_is_down_the_ai_hears_no_details(start):
    _, (answer,), log = start(("query_metric", REVENUE), AI_DB_PORT="5999")
    assert answer.is_error and words(answer) == "Error executing tool query_metric"
    assert "IOException" in log[0]["error"]
    assert not any(secret in json.dumps(log) + words(answer) for secret in SECRETS)


def test_only_the_server_has_the_passwords(start, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "key-of-the-model")
    for name in settings.FOR_THE_SERVER:
        if name in os.environ:
            monkeypatch.setenv(name, os.environ[name])
    program = settings.tool_server()
    assert program.env["AI_READER_DB_PASSWORD"] in SECRETS
    assert "GROQ_API_KEY" not in program.env and "POSTGRES_PASSWORD" not in program.env
    assert not any(secret in os.environ.values() for secret in SECRETS)
