"""Tests for our own rules on the Ossie model. They need no database.

Run from the repository root:
    uv run --no-project --with pytest --with pyyaml pytest tests/test_semantic_model.py
"""

import sys
from pathlib import Path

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
