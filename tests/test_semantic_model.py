"""Tests for our own rules on the Ossie model. They need no running service.

Run from the repository root:
    uv run --no-project --with pytest --with pyyaml --with duckdb \
        pytest tests/test_semantic_model.py
"""

import sys
from pathlib import Path

import duckdb
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from semantic_layer.model import find_problems, load_model, metric_query  # noqa: E402


@pytest.fixture
def model():
    return load_model(ROOT / "semantic" / "ga_analytics.ossie.yaml")


def metric(model, name):
    return next(m for m in model["metrics"] if m["name"] == name)


def set_dax(metric, formula):
    metric["expression"]["nonportable_dialects"][0]["expression"] = formula


def test_the_real_model_has_no_problems(model):
    assert find_problems(model) == []


def test_a_metric_needs_a_dax_form(model):
    del metric(model, "users")["expression"]["nonportable_dialects"]
    assert find_problems(model) == ["Metric users needs an SQL and a DAX form."]


def test_unknown_columns_are_found_in_both_forms(model):
    metric(model, "orders")["expression"]["sql"] = "SUM(fct_sessions.orderz)"
    set_dax(metric(model, "users"), "DISTINCTCOUNT(fct_sessions[visitor])")
    problems = " ".join(find_problems(model))
    assert "fct_sessions.orderz" in problems
    assert "fct_sessions.visitor," in problems


def test_sql_and_dax_must_use_the_same_facts(model):
    set_dax(metric(model, "total_revenue"), "SUM(agg_daily_channel[revenue])")
    assert "different tables" in find_problems(model)[0]


def test_the_ai_needs_synonyms(model):
    del metric(model, "users")["ai_context"]["synonyms"]
    assert "no synonyms" in find_problems(model)[0]


def test_a_monthly_change_is_grouped_by_month(model):
    query = metric_query(model, "revenue_change")
    assert "join lake.gold.dim_date" in query
    assert "group by dim_date.year, dim_date.month" in query
    assert "group by" not in metric_query(model, "total_revenue")


def test_a_weekly_change_is_grouped_by_week(model):
    query = metric_query(model, "revenue_weekly_change")
    assert query.endswith("group by dim_date.week_start order by dim_date.week_start")


@pytest.fixture
def gold():
    """A tiny Gold. One visit per line: date, channel, revenue. Channel 3 skips a period."""
    visits = [
        ("2016-11-14", 1, 10), ("2016-11-21", 1, 30), ("2016-11-28", 1, 60),
        ("2016-12-05", 1, 30), ("2017-01-09", 1, 60),
        ("2016-11-14", 2, 90), ("2016-11-21", 2, 45), ("2016-11-28", 2, 90),
        ("2016-12-05", 2, 45), ("2017-01-09", 2, 90),
        ("2016-11-14", 3, 1), ("2016-11-28", 3, 6), ("2017-01-09", 3, 6),
    ]  # fmt: skip
    db = duckdb.connect()
    db.execute("attach ':memory:' as lake")
    db.execute("create schema lake.gold")
    db.execute(
        "create table lake.gold.dim_date as select day::date as date_key, "
        "year(day) as year, month(day) as month, "
        "date_trunc('week', day)::date as week_start, true as is_complete_week "
        "from range(date '2016-10-31', date '2017-03-06', interval 1 day) as d(day)"
    )
    db.execute(
        "create table lake.gold.fct_sessions (session_date date, channel_key int, "
        "revenue decimal(18, 6), session_key int, visitor_key int, visits int, "
        "bounces int, transactions int)"
    )
    db.executemany(
        "insert into lake.gold.fct_sessions values (?, ?, ?, ?, ?, 1, 1, 1)",
        [(*visit, number, number) for number, visit in enumerate(visits)],
    )
    return db


CHANGES = [m["name"] for m in load_model()["metrics"] if m["name"].endswith("_change")]


def results(gold, model, name, channel=None):
    """Return one value per period, for all visits or filtered to one channel."""
    query = metric_query(model, name)
    if channel:
        query = query.replace(" group by ", f" where channel_key = {channel} group by ")
    return [value for (value,) in gold.execute(query).fetchall()]


def test_a_change_compares_neighbouring_periods(gold, model):
    weeks = results(gold, model, "revenue_weekly_change", channel=1)
    assert weeks == [None, 2, 1, -0.5, None]
    months = results(gold, model, "revenue_change", channel=1)
    assert months == [None, pytest.approx(-0.7), 1]


@pytest.mark.parametrize("name", CHANGES)
def test_a_change_never_skips_an_empty_period(gold, model, name):
    assert set(results(gold, model, name, channel=3)) == {None}


@pytest.mark.parametrize("name", CHANGES)
def test_a_change_with_another_grouping_is_empty(gold, model, name):
    start, end = metric_query(model, name).rsplit(" order by ", 1)
    query = f"{start}, channel_key order by {end}"
    assert {value for (value,) in gold.execute(query).fetchall()} == {None}
