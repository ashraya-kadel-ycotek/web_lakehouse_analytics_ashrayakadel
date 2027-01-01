# /// script
# requires-python = ">=3.13"
# dependencies = ["pydantic-ai-slim[groq]==2.85.0", "pyyaml>=6"]
# ///
"""Ask the Groq models the same questions and score the answers.

It uses the real Ossie model and the real Gold tables, which are only read.
Run from the repository root, with the containers running and GROQ_API_KEY in .env:

    uv run --env-file .env agent/model_trial.py

The result is printed as Markdown. It takes a few minutes, because the free plan of
Groq allows 8,000 tokens a minute.
"""

# shortcut: a small version of the tools, replace it with the real ones when they exist.

import asyncio
import json
import os
import re
import subprocess
import time
from datetime import date, timedelta
from pathlib import Path
from threading import Lock
from typing import Literal

import yaml
from groq import AsyncGroq
from pydantic import BaseModel
from pydantic_ai import Agent, ModelRetry, UsageLimits, capture_run_messages
from pydantic_ai.messages import ToolCallPart
from pydantic_ai.models.groq import GroqModel
from pydantic_ai.providers.groq import GroqProvider

MODELS = ["openai/gpt-oss-120b", "qwen/qwen3.8-27b"]
FIRST_DATE, LAST_DATE = date(2016, 11, 1), date(2017, 2, 28)

OSSIE = yaml.safe_load(
    (Path(__file__).resolve().parents[1] / "semantic" / "ga_analytics.ossie.yaml").read_text()
)
METRICS = {metric["name"]: metric for metric in OSSIE["metrics"]}
COLUMNS = {
    table["name"]: {
        field["name"]: field["description"]
        for field in table["fields"]
        if not field.get("extended_metadata", {}).get("hidden")
    }
    for table in OSSIE["datasets"]
}
ONE_QUERY = Lock()


def run_sql(sql: str) -> list[dict]:
    """Read Gold through dbt, which already knows the connection."""
    command = ["docker", "exec", "-w", "/opt/airflow/dbt"]
    for setting in (
        "DBT_PROFILES_DIR=/opt/airflow/dbt",
        "DBT_TARGET_PATH=/tmp/trial",
        "DBT_LOG_PATH=/tmp/trial",
        "DBT_SEND_ANONYMOUS_USAGE_STATS=false",
    ):
        command += ["-e", setting]
    command += ["web-analytics-airflow-scheduler", "/home/airflow/dbt-venv/bin/dbt", "--quiet"]
    command += ["show", "--output", "json", "--limit", "50"]
    command += ["--inline", f"select * from ({sql}) as answer"]
    with ONE_QUERY:
        output = subprocess.run(command, capture_output=True, text=True).stdout
    if "{" not in output:
        raise RuntimeError(output[-500:])
    return json.loads(output[output.index("{") :])["show"]


# The tools ------------------------------------------------------------------


class Filter(BaseModel):
    column: str
    operator: Literal["=", "!="]
    value: str


def table_of(column: str) -> str:
    table, _, name = column.partition(".")
    if name not in COLUMNS.get(table, {}):
        raise ModelRetry(f"Unknown column {column}. Use describe_dataset to see the columns.")
    return table


def build_sql(metrics, start, end, group_by, filters, order_by, limit) -> str:
    formulas = {name: METRICS[name]["expression"]["sql"] for name in metrics}
    facts = set(re.findall(r"\b(fct_\w+)\.", " ".join(formulas.values())))
    if len(facts) != 1:
        raise ModelRetry("These metrics come from different tables. Ask for them separately.")
    fact = facts.pop()

    values = [*group_by, *(f"{sql} as {name}" for name, sql in formulas.items())]
    query = f"select {', '.join(values)} from lake.gold.{fact} as {fact}"
    for table in sorted({table_of(c) for c in [*group_by, *(f.column for f in filters)]} - {fact}):
        link = next(
            (r for r in OSSIE["relationships"] if (r["from"], r["to"]) == (fact, table)), None
        )
        if not link:
            raise ModelRetry(f"{fact} has no link to {table}.")
        pairs = zip(link["from_columns"], link["to_columns"], strict=True)
        on = " and ".join(f"{fact}.{a} = {table}.{b}" for a, b in pairs)
        query += f" join lake.gold.{table} as {table} on {on}"

    query += f" where {fact}.session_date between date '{start}' and date '{end}'"
    for item in filters:
        value = item.value.replace("'", "''")
        query += f" and {item.column} {item.operator} '{value}'"
    if group_by:
        query += " group by all"
    if order_by:
        query += f" order by {order_by} desc"
    return f"{query} limit {max(1, min(limit, 50))}"


def list_metrics() -> list[str]:
    """Names, meaning and synonyms of all metrics."""
    return [
        f"{name}: {m['description']} Synonyms: {', '.join(m['ai_context']['synonyms'])}"
        for name, m in METRICS.items()
        if not name.endswith("_change")
    ]


def describe_dataset(table: str) -> dict:
    """Columns of one table. Dimension tables hold the columns for grouping and filtering.

    Args:
        table: dim_date, dim_channel, dim_device, dim_geography, dim_page, dim_product or dim_visitor.
    """
    if table not in COLUMNS:
        raise ModelRetry(f"Unknown table. Tables: {', '.join(COLUMNS)}")
    return {f"{table}.{name}": text for name, text in COLUMNS[table].items()}


def query_metric(
    metrics: list[str],
    start_date: date,
    end_date: date,
    group_by: list[str] = [],
    filters: list[Filter] = [],
    compare_with_previous: Literal["none", "month", "week"] = "none",
    order_by: str | None = None,
    limit: int = 50,
) -> dict:
    """The normal way to get numbers. Our code builds the SQL from the semantic model.

    Args:
        metrics: names from list_metrics, all from the same fact table.
        start_date: first day.
        end_date: last day.
        group_by: columns as table.column, for example dim_channel.channel_grouping.
        filters: conditions on columns as table.column.
        compare_with_previous: only without group_by. Also returns the period before, the difference
            and the change in percent. Never calculate these yourself.
        order_by: only the name of one metric. The highest value comes first.
        limit: number of rows, at most 50.
    """
    if unknown := [name for name in metrics if name not in METRICS]:
        raise ModelRetry(f"Unknown metrics {unknown}. Use list_metrics.")
    if any(name.endswith("_change") for name in metrics):
        raise ModelRetry("Use the plain metric with compare_with_previous.")
    if start_date < FIRST_DATE or end_date > LAST_DATE:
        raise ModelRetry(f"Data covers only {FIRST_DATE} to {LAST_DATE}.")
    if order_by and order_by not in metrics:
        raise ModelRetry("order_by must be the name of one of the metrics.")
    if compare_with_previous != "none" and group_by:
        raise ModelRetry("compare_with_previous works only without group_by.")

    rows = run_sql(build_sql(metrics, start_date, end_date, group_by, filters, order_by, limit))
    answer = {
        "dates": f"{start_date} to {end_date}",
        "rows": rows,
        "notes": {name: METRICS[name]["ai_context"].get("instructions") for name in metrics},
    }
    if compare_with_previous == "none":
        return answer

    weekly = compare_with_previous == "week"
    if weekly:
        before = start_date - timedelta(days=7), end_date - timedelta(days=7)
    else:
        last_day = start_date.replace(day=1) - timedelta(days=1)
        before = last_day.replace(day=1), last_day
    if before[0] < FIRST_DATE:
        raise ModelRetry("There is no data for the period before.")
    new, old = rows[0], run_sql(build_sql(metrics, *before, [], filters, None, 1))[0]
    change = "_weekly_change" if weekly else "_change"
    return answer | {
        "previous_dates": f"{before[0]} to {before[1]}",
        "previous": old,
        "difference": {name: round(new[name] - old[name], 4) for name in metrics},
        "change_percent": {name: round((new[name] / old[name] - 1) * 100, 1) for name in metrics},
        "notes_on_change": [
            METRICS[name]["ai_context"].get("instructions")
            for name in (metric.removeprefix("total_") + change for metric in metrics)
            if name in METRICS
        ],
    }


def run_readonly_sql(sql: str) -> str:
    """Only when no metric fits: one SELECT on Gold. The result is "not a governed metric"."""
    return "Not available in this trial. Use query_metric."


def explain_result() -> str:
    """SQL, freshness and model version of the last result. Only when the user asks for them."""
    return "Not available in this trial."


def weekly_summary(week_start: date) -> str:
    """All numbers for a written weekly report. Only when the user asks for such a report."""
    return "Not available in this trial."


def ask_user(question: str, choices: list[str]) -> str:
    """Ask back with 2 or 3 choices when the question can mean different things. Then stop."""
    return "The question is shown to the user. Stop now."


def create_chart(type: Literal["bar", "line"], x: str, y: list[str]) -> str:
    """Draw a chart of the last result. Only when the user asks for a chart."""
    return "The chart is shown."


TOOLS = [
    list_metrics,
    describe_dataset,
    query_metric,
    run_readonly_sql,
    explain_result,
    weekly_summary,
    ask_user,
    create_chart,
]

PROMPT = f"""You are a web analyst for the Google Merchandise Store. Answer in short, simple sentences.
Every number comes from a tool. Never calculate or guess a number.
Use query_metric whenever a metric fits. Look up names you do not know with list_metrics and describe_dataset.
When a question can mean different things, use ask_user and give no number.
"Last month" is the newest complete month with data: 2017-02-01 to 2017-02-28.
A month without a year is the one in the data: November and December 2016, January and February 2017.
{OSSIE["ai_context"]["instructions"]}"""


# The questions and their scoring --------------------------------------------


def has(text: str, *numbers: float) -> bool:
    """Is every number in the text? $116,111.60 and 116111.6 are the same."""
    found = {float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}
    return found.issuperset(numbers)


def expected_numbers() -> tuple[list[float], list[float]]:
    """Calculate the right numbers with own SQL, without the tool that is tested."""
    months = run_sql(
        "select month(session_date) as month, round(sum(revenue), 2) as revenue"
        " from lake.gold.fct_sessions where session_date >= date '2017-01-01' group by 1 order by 1"
    )
    january, february = (row["revenue"] for row in months)
    top = run_sql(
        "select product_category, round(sum(product_revenue), 2) as revenue"
        " from lake.gold.fct_product_events join lake.gold.dim_product using (product_key)"
        " join lake.gold.dim_geography using (geography_key)"
        " where country = 'United States' and month(session_date) = 12"
        " group by 1 order by 2 desc limit 5"
    )
    return [january, february, round((february / january - 1) * 100, 1)], [r["revenue"] for r in top]


async def ask(agent: Agent, question: str) -> dict:
    start = time.monotonic()
    with capture_run_messages() as messages:
        try:
            result = await agent.run(question, usage_limits=UsageLimits(request_limit=8))
            text, usage = result.output, result.usage
        except Exception as error:
            text, usage = f"FAILED: {type(error).__name__}: {error}", None
    return {
        "text": text.replace("\u202f", " ").replace("\u2011", "-"),
        "tools": [p for m in messages for p in m.parts if isinstance(p, ToolCallPart)],
        "requests": usage.requests if usage else "",
        "tokens": usage.input_tokens + usage.output_tokens if usage else "",
        "seconds": round(time.monotonic() - start),
    }


async def try_model(name: str, questions: dict) -> str:
    # The client waits as long as Groq asks when a limit is reached.
    client = AsyncGroq(api_key=os.environ["GROQ_API_KEY"], max_retries=8)
    agent = Agent(
        GroqModel(name, provider=GroqProvider(groq_client=client)),
        instructions=PROMPT,
        tools=TOOLS,
        retries=3,
        model_settings={
            "temperature": 0.2,
            "max_tokens": 2000,
            "extra_body": {"reasoning_effort": "low"},
        },
    )
    summary, details, right = "", "", 0
    for question, is_right in questions.items():
        answer = await ask(agent, question)
        used = [part.tool_name for part in answer["tools"]]
        ok = not answer["text"].startswith("FAILED") and is_right(answer["text"], used)
        right += ok
        summary += (
            f"| {question} | {'Right' if ok else '**Wrong**'} | {answer['requests']}"
            f" | {answer['tokens']} | {answer['seconds']} |\n"
        )
        calls = "\n".join(f"- `{p.tool_name}` {p.args_as_json_str()}" for p in answer["tools"])
        details += f"\n**{question}**\n\n{calls}\n\n{answer['text']}\n"
    return (
        f"\n### {name}: {right} of {len(questions)}\n\n"
        "| Question | Score | Requests | Tokens | Seconds |\n|---|---|---|---|---|\n"
        f"{summary}{details}"
    )


async def main() -> None:
    revenue, categories = expected_numbers()
    print(f"Expected revenue (January, February, change): {revenue}")
    print(f"Expected categories: {categories}", flush=True)
    questions = {
        "How did revenue last month compare with the month before?": lambda text, tools: has(
            text, *revenue, 17859.5
        ),
        "Which 5 product categories earned the most in the United States in December?": (
            lambda text, tools: has(text, *categories)
        ),
        "What is the best product?": lambda text, tools: "ask_user" in tools
        and "query_metric" not in tools,
        "What was the revenue in August 2016?": lambda text, tools: "$" not in text
        and "2016" in text,
    }
    for report in await asyncio.gather(*(try_model(name, questions) for name in MODELS)):
        print(report)


if __name__ == "__main__":
    asyncio.run(main())
