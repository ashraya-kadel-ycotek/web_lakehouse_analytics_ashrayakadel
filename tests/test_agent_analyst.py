"""Tests of the analyst with a pretended AI. They cost nothing, but need the containers.

Run from the repository root:
    uv run --no-project --env-file .env --with pytest --with duckdb==1.5.2 --with pyyaml \
        --with "pydantic-ai-slim[groq,mcp]==2.85.0" pytest tests/test_agent_analyst.py
"""

import asyncio
import csv
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "agent"), str(ROOT / "src")]

if "AI_READER_DB_PASSWORD" not in os.environ:
    pytest.skip("needs the running containers and .env", allow_module_level=True)

from pydantic_ai import models  # noqa: E402
from pydantic_ai.exceptions import ModelHTTPError  # noqa: E402
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart  # noqa: E402
from pydantic_ai.models.fallback import FallbackModel  # noqa: E402
from pydantic_ai.models.function import FunctionModel  # noqa: E402
from pydantic_ai.usage import RequestUsage  # noqa: E402

import analyst  # noqa: E402
import costs  # noqa: E402
import memory  # noqa: E402
import settings  # noqa: E402

models.ALLOW_MODEL_REQUESTS = False  # No test may reach Groq.

ORDERS = ToolCallPart("query_metric", {"metrics": ["orders"], "period": "last_month"})


@pytest.fixture(autouse=True)
def own_files(monkeypatch, tmp_path):
    for name in settings.FOR_THE_SERVER:
        if name in os.environ:
            monkeypatch.setenv(name, os.environ[name])
    monkeypatch.setenv("AI_LOG_FILE", str(tmp_path / "calls.jsonl"))
    monkeypatch.setattr(memory, "FILE", tmp_path / "chats.json")
    monkeypatch.setattr(analyst, "LOG_FILE", tmp_path / "questions.jsonl")
    monkeypatch.setattr(costs, "FILE", tmp_path / "costs.csv")


def script(*replies):
    """Pretend to be the AI: give the replies one after the other. Keep what it was told."""
    told, left = [], list(replies)

    def reply(messages, info):
        told.append(messages)
        part = left.pop(0)
        if isinstance(part, Exception):
            raise part
        return ModelResponse(parts=[TextPart(part) if isinstance(part, str) else part])

    return FunctionModel(reply), told


def ask(model, *questions, chat="chat"):
    async def talk():
        async with analyst.Analyst(model) as one:
            return [[event async for event in one.ask(question, chat)] for question in questions]

    return asyncio.run(talk())


def test_a_question_gives_steps_an_answer_and_its_origin():
    model, _ = script(ORDERS, "There were 733 orders from 1 to 28 February 2017.")
    (events,) = ask(model, "How many orders last month?")
    assert [event["type"] for event in events] == ["step", "done", "answer"]
    answer = events[-1]
    assert answer["unproven"] == [] and "failed" not in answer
    assert answer["results"][0]["data"] == [{"orders": 733}]
    assert "SUM(fct_sessions.transactions)" in answer["results"][0]["sql"]


BY_CHANNEL = ToolCallPart(
    "query_metric",
    {
        "metrics": ["orders"],
        "period": "last_month",
        "group_by": ["dim_channel.channel_grouping"],
        "compare_with": "previous_month",
    },
)


def chart_of(y, answer="Most orders came from Referral."):
    form = {"answer": answer, "type": "bar", "x": "channel_grouping", "y": y}
    return ToolCallPart("create_chart", form)


def test_a_chart_comes_with_the_answer_and_shows_the_numbers_of_the_result():
    model, told = script(BY_CHANNEL, chart_of(["orders", "orders_previous"]))
    (events,) = ask(model, "Orders by channel as a chart?")
    answer = events[-1]
    assert len(told) == 2 and answer["text"] == "Most orders came from Referral."
    drawn = {point["label"]: point["values"] for point in answer["chart"]["points"]}
    rows = answer["results"][0]["data"]
    assert drawn == {r["channel_grouping"]: [r["orders"], r["orders_previous"]] for r in rows}
    assert [event["tool"] for event in events if event["type"] == "step"][-1] == "create_chart"
    assert memory.recall("chat")[0]["forms"][-1]["create_chart"]["y"] == [
        "orders",
        "orders_previous",
    ]


def test_a_wrong_chart_is_sent_back_once_and_then_left_out():
    model, told = script(BY_CHANNEL, chart_of(["profit"]), chart_of(["orders"]))
    (events,) = ask(model, "Orders by channel as a chart?")
    assert "no column profit" in str(told[-1][-1]) and events[-1]["chart"]["points"]

    model, _ = script(BY_CHANNEL, chart_of(["profit"]), chart_of(["profit"]))
    (events,) = ask(model, "Orders by channel as a chart?")
    assert events[-1]["chart"] is None and events[-1]["text"] and "failed" not in events[-1]


def test_a_chart_written_as_text_is_sent_back():
    text = 'Most came from Referral.\n{"type": "bar", "x": "channel_grouping", "y": ["orders"]}'
    model, told = script(BY_CHANNEL, text, chart_of(["orders"]))
    (events,) = ask(model, "Orders by channel as a chart?")
    assert "Call create_chart" in str(told[-1][-1]) and events[-1]["chart"]["points"]
    assert "{" not in events[-1]["text"]


def test_an_invented_number_next_to_a_chart_is_sent_back():
    wrong = chart_of(["orders"], "There were 98765 orders.")
    model, told = script(BY_CHANNEL, wrong, chart_of(["orders"]))
    (events,) = ask(model, "Orders by channel as a chart?")
    assert "98765" in str(told[-1][-1]) and events[-1]["unproven"] == []


def test_a_wrong_year_is_sent_back_too():
    right = "There were 733 orders in February 2017."
    model, _ = script(ORDERS, "There were 733 orders in February 2023.", right)
    (events,) = ask(model, "How many orders last month?")
    assert events[-1]["text"] == right and events[-1]["unproven"] == []


def test_an_invented_number_is_sent_back_once():
    model, told = script(ORDERS, "There were 999 orders.", "There were 733 orders.")
    (events,) = ask(model, "How many orders last month?")
    assert events[-1]["text"] == "There were 733 orders." and events[-1]["unproven"] == []
    assert "No tool gave these numbers: 999" in str(told[-1])


def test_an_invented_number_that_stays_gets_a_warning():
    model, _ = script(ORDERS, "There were 999 orders.", "I am sure, 999 orders.")
    (events,) = ask(model, "How many orders last month?")
    assert events[-1]["unproven"] == [999]


@pytest.mark.parametrize(
    "text, numbers",
    [
        ("$116,111.60, up 9.3% (1 to 28 February 2017)", {116111.6, 9.3, 2017}),
        ("7 channels, 12 orders", set()),
        ("about $116K", {116}),
    ],
)
def test_which_numbers_are_checked(text, numbers):
    assert analyst.numbers_in(text) == numbers


def test_an_unclear_question_is_asked_back():
    choices = ["Which product earned the most?", "Which product sold the most units?"]
    back = ToolCallPart("ask_user", {"question": "By revenue or by units?", "choices": choices})
    model, _ = script(back)
    (events,) = ask(model, "What is the best product?")
    assert [event["type"] for event in events] == ["answer"]
    assert events[0]["text"] == "By revenue or by units?" and events[0]["choices"] == choices


def test_a_refused_form_can_be_corrected():
    wrong = ToolCallPart("query_metric", {"metrics": ["order"], "period": "last_month"})
    model, _ = script(wrong, ORDERS, "There were 733 orders.")
    (events,) = ask(model, "How many orders last month?")
    refused = [event for event in events if event["type"] == "done" and not event["ok"]]
    assert (
        "Did you mean orders" in refused[0]["text"]
        and events[-1]["text"] == "There were 733 orders."
    )


def test_only_the_last_three_questions_are_remembered():
    replies = [reply for n in range(5) for reply in (ORDERS, f"Answer number {n}.")]
    model, told = script(*replies)
    ask(model, *[f"Question number {n}?" for n in range(5)])
    last = str(told[-1][0].parts)
    assert "Question number 1?" in last and "Question number 3?" in last
    assert "Question number 0?" not in last
    saved = json.loads(memory.FILE.read_text())["chat"]
    assert [turn["question"] for turn in saved] == [f"Question number {n}?" for n in (2, 3, 4)]
    assert saved[0]["forms"] == [{"metrics": ["orders"], "period": "last_month"}]


def test_chats_do_not_see_each_other():
    memory.remember("other", "A secret question?", [], "A secret answer.")
    model, told = script("Hello.")
    ask(model, "Hi", chat="mine")
    assert "secret" not in str(told)


def busy(seconds):
    headers = {"retry-after": str(seconds)}
    return ModelHTTPError(429, "groq", body="limit reached", headers=headers)


def test_the_backup_model_answers_when_the_main_one_is_at_its_limit():
    main, _ = script(busy(30))
    backup, _ = script("Hello.")
    (events,) = ask(analyst.PatientModel(FallbackModel(main, backup)), "Hi")
    assert [event["type"] for event in events] == ["answer"] and events[0]["text"] == "Hello."


def test_when_both_are_at_their_limit_the_page_hears_how_long(monkeypatch):
    slept = []

    async def sleep(seconds):
        slept.append(seconds)

    monkeypatch.setattr(analyst.asyncio, "sleep", sleep)
    main, _ = script(busy(30), "Hello.")
    backup, _ = script(busy(12))
    (events,) = ask(analyst.PatientModel(FallbackModel(main, backup)), "Hi")
    assert events[0] == {"type": "waiting", "seconds": 12} and 12.5 in slept
    assert events[-1]["text"] == "Hello."


def test_a_limit_for_the_whole_day_is_said_and_not_waited_for():
    main, _ = script(busy(3600))
    backup, _ = script(busy(7200))
    (events,) = ask(analyst.PatientModel(FallbackModel(main, backup)), "Hi")
    assert events[-1]["failed"] and "Try again in 60 minutes" in events[-1]["text"]


def test_an_endless_ai_is_stopped():
    model, _ = script(*[ORDERS] * 30)
    (events,) = ask(model, "How many orders last month?")
    assert events[-1]["failed"] and len([e for e in events if e["type"] == "step"]) <= 10


def test_every_question_is_in_the_log():
    model, _ = script(ORDERS, "There were 733 orders.")
    ask(model, "How many orders last month?")
    line = json.loads(analyst.LOG_FILE.read_text())
    assert (
        line["question"] == "How many orders last month?"
        and line["text"] == "There were 733 orders."
    )
    assert line["calls"] == [{"metrics": ["orders"], "period": "last_month"}]
    assert line["results"] == ["r1"] and line["requests"] == 2 and "seconds" in line


# Weekly summary ------------------------------------------------------------

SUMMARY = ToolCallPart("weekly_summary", {"week": "2017-02-22"})


def test_the_summary_is_written_from_the_given_numbers_only():
    model, told = script(SUMMARY, "Revenue: $25,145.27, -42.1%, without large orders -1.6 %.")
    (events,) = ask(model, "Write the summary of last week.")
    assert [event["type"] for event in events] == ["step", "done", "answer"]
    answer = events[-1]
    assert answer["text"].startswith("**Weekly summary, 2017-02-20 to 2017-02-26**")
    assert len(answer["results"]) == 5 and answer["requests"] == 2 and answer["unproven"] == []
    writer = str(told[1])
    assert "You have no tools" in writer and "Write the summary of last week" not in writer
    assert memory.recall("chat")[0]["forms"] == [{"weekly_summary": "2017-02-20 to 2017-02-26"}]


def test_a_wrong_number_in_the_summary_is_sent_back():
    model, _ = script(SUMMARY, "Revenue: $25,999, or -1.6%.", "Revenue: $25,145.27, or -1.6%.")
    (events,) = ask(model, "Write the summary of last week.")
    assert "$25,145.27" in events[-1]["text"] and events[-1]["unproven"] == []


def test_a_summary_may_not_hide_the_large_order():
    hidden, told_all = "Revenue fell 42.1%.", "Revenue fell 42.1%, or 1.6% without large orders."
    model, _ = script(SUMMARY, hidden, told_all)
    (events,) = ask(model, "Write the summary of last week.")
    assert events[-1]["text"].endswith(told_all)


def test_a_week_without_data_has_no_summary():
    model, _ = script(ToolCallPart("weekly_summary", {"week": "2016-08-01"}))
    (events,) = ask(model, "Write the summary of the first week of August 2016.")
    assert events[-1]["failed"] and "There is no data" in events[-1]["text"]
    assert not events[1]["ok"]


# Costs ---------------------------------------------------------------------

MAIN, BACKUP = "openai/gpt-oss-120b", "qwen/qwen3.8-27b"


def rows():
    with costs.FILE.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def test_the_cost_follows_the_prices_of_each_model():
    main = RequestUsage(input_tokens=3000, cache_read_tokens=1000, output_tokens=100)
    backup = RequestUsage(input_tokens=1000, output_tokens=10)
    # By hand: 2,000 x 0.33 + 1,000 x 0.17 + 100 x 0.71 = 901, and 1,000 x 0.80 + 10 x 4 = 840.
    used = costs.add_up([(MAIN, main), (BACKUP, backup)])
    assert used["cost_usd"] == 0.001741 and used["models"] == f"{MAIN} + {BACKUP}"
    assert costs.add_up([("new/model", main)])["cost_usd"] is None


def test_every_question_gets_a_row_and_the_total_grows(monkeypatch):
    replies = [ORDERS, "There were 733 orders.", "Hello.", RuntimeError("broken")]
    model, _ = script(*replies)
    monkeypatch.setitem(costs.PRICES, model.model_name, (1, 1, 1))
    first, second = ask(model, '=1+1, "really"?', "Hi")
    one, two = rows()
    assert one["question"] == '\'=1+1, "really"?' and one["requests"] == "2"
    assert first[-1]["cost_usd"] == float(one["cost_usd"]) > 0
    total = float(one["cost_usd"]) + float(two["cost_usd"])
    assert second[-1]["total_cost_usd"] == float(two["total_cost_usd"]) == pytest.approx(total)
    with pytest.raises(RuntimeError):
        ask(model, "And now?")
    assert rows()[-1]["status"] == "stopped"


def test_a_stopped_question_keeps_its_cost():
    model, _ = script(ORDERS, "There were 733 orders.")

    async def stop_early():
        async with analyst.Analyst(model) as one:
            events = one.ask("How many orders last month?", "chat")
            assert (await anext(events))["type"] == "step"
            await events.aclose()
            await asyncio.sleep(0.2)

    asyncio.run(stop_early())
    (row,) = rows()
    assert row["status"] == "stopped" and int(row["input_tokens"]) > 0
