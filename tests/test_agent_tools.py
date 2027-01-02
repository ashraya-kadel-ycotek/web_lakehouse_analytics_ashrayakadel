"""Tests of the tools of the AI analyst. They need no AI, but the running containers.

Run from the repository root:
    uv run --no-project --env-file .env --with pytest --with duckdb==1.5.2 \
        --with pyyaml --with pydantic pytest tests/test_agent_tools.py
"""

import os
import sys
from datetime import date, timedelta
from pathlib import Path

import duckdb
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "agent"), str(ROOT / "src")]

if "AI_READER_DB_PASSWORD" not in os.environ:
    pytest.skip("needs the running containers and .env", allow_module_level=True)

import gold  # noqa: E402
import query  # noqa: E402
import tools  # noqa: E402
from gold import Refused  # noqa: E402
from query import Filter, MetricFilter  # noqa: E402

from semantic_layer.model import metric_query  # noqa: E402

TABLES = set(query.ossie()["tables"])
PLAIN = [name for name in query.ossie()["metrics"] if not name.endswith("_change")]
CHANGES = [name for name in query.ossie()["metrics"] if name.endswith("_change")]


def numbers(answer: dict) -> list[dict]:
    """Return the exact numbers behind an answer, not the texts for the AI."""
    return tools.RESULTS[answer["result_id"]]["data"]


# The SQL check (lock 3) -----------------------------------------------------


@pytest.mark.parametrize(
    "sql",
    [
        "select count(*) from fct_sessions",
        "select sum(revenue) from lake.gold.fct_sessions where session_date < date '2017-01-01'",
        "with w as (select date_trunc('week', session_date) as week, sum(revenue) as r"
        " from gold.fct_sessions group by 1) select avg(r), median(r) from w",
        "select channel_grouping, row_number() over (order by count(*) desc)"
        " from fct_sessions join dim_channel using (channel_key) group by 1",
        "select * from dim_device where browser like 'Chrom%' union all select * from dim_device",
    ],
)
def test_normal_queries_are_allowed(sql):
    assert tools.run_readonly_sql(sql)["label"].startswith("This is not a governed metric")


@pytest.mark.parametrize(
    "sql",
    [
        "delete from fct_sessions",
        "create secret s (type s3, key_id 'a', secret 'b')",
        "attach '/tmp/x.db' as x",
        "copy (select 1) to '/tmp/x.csv'",
        "set enable_external_access = true",
        "select 1 from fct_sessions; drop table fct_sessions",
        "select * from lake.silver.slv_sessions",
        "select (select max(visit_id) from lake.silver.slv_sessions) from fct_sessions",
        "with s as (select * from silver.slv_sessions) select * from s",
        "select * from __ducklake_metadata_lake.ducklake.ducklake_table",
        "select * from read_csv('/etc/passwd')",
        "select * from '/etc/passwd'",
        "select * from postgres_query('__ducklake_metadata_lake', 'select 1')",
        "select * from query('drop table x')",
        "select * from duckdb_secrets()",
        "select * from information_schema.tables",
        "select current_setting('home_directory') from fct_sessions",
        "select * from fct_sessions at (version => 300)",
        "with recursive r as (select 1 as a union all select a + 1 from r) select * from r, dim_date",
        "with duckdb_settings as (select 1) select * from duckdb_settings, dim_date",
        "show tables",
        "describe fct_sessions",
        "select 1",
        "this is no sql",
    ],
)
def test_everything_else_is_refused(sql):
    with pytest.raises(Refused):
        tools.run_readonly_sql(sql)


def test_a_slow_query_is_stopped(monkeypatch):
    monkeypatch.setattr(gold, "MAX_SECONDS", 0.2)
    slow = "select count(*) from fct_hits a join fct_hits b on a.hit_number < b.hit_number"
    with pytest.raises(Refused, match="took longer"):
        tools.run_readonly_sql(slow)


def test_at_most_50_rows_and_the_ai_is_told():
    answer = tools.run_readonly_sql("select * from dim_geography")
    assert len(answer["rows"]) == 50 and "first 50 rows" in answer["more_rows"]


class Crashing:
    """A connection that fails as DuckDB sometimes does while it reads a file."""

    def execute(self, sql, values):
        raise duckdb.InternalException("Information loss on integer cast")

    def interrupt(self):
        pass


def test_after_a_crash_a_new_connection_gives_the_answer(monkeypatch):
    monkeypatch.setattr(gold, "_connection", Crashing())
    assert gold.run("select count(*) from dim_date")[1] == [(731,)]


def test_a_second_crash_is_an_error_and_no_wrong_answer(monkeypatch):
    monkeypatch.setattr(gold, "_connection", Crashing())
    monkeypatch.setattr(gold, "connect", Crashing)
    with pytest.raises(duckdb.InternalException):
        gold.run("select count(*) from dim_date")


# The numbers ----------------------------------------------------------------


@pytest.mark.parametrize("name", PLAIN)
def test_a_metric_equals_its_ossie_formula(name):
    expected = gold.run(metric_query(query.load_model(), name))[1][0][0]
    found = numbers(tools.query_metric([name], "all"))[0][name]
    assert found == pytest.approx(float(expected), rel=1e-12)


@pytest.mark.parametrize("name", CHANGES)
def test_a_comparison_equals_the_change_in_ossie(name):
    """Every month or week of the data, also the ones without a comparison."""
    weekly = name.endswith("_weekly_change")
    metric = (
        name.removesuffix("_change").removesuffix("_weekly").replace("revenue", "total_revenue")
    )
    period = "week_start" if weekly else "make_date(dim_date.year, dim_date.month, 1)"
    first_part = "select min(dim_date.week_start)," if weekly else f"select min({period}),"
    sql = metric_query(query.load_model(), name).replace("select ", first_part + " ", 1)
    expected = gold.run(sql)[1]
    assert len(expected) == (18 if weekly else 4)

    for start, change in expected:
        end = (
            start + timedelta(6)
            if weekly
            else (start + timedelta(31)).replace(day=1) - timedelta(1)
        )
        kind = "previous_week" if weekly else "previous_month"
        row = numbers(tools.query_metric([metric], "dates", start, end, compare_with=kind))[0]
        found = row.get(f"{metric}_change")
        assert found == (None if change is None else pytest.approx(float(change), rel=1e-9)), start


def test_a_comparison_with_a_split_adds_up():
    split = dict(group_by=["dim_channel.channel_grouping"], compare_with="previous_week")
    rows = numbers(tools.query_metric(["total_revenue"], "last_week", **split))
    total = numbers(
        tools.query_metric(["total_revenue"], "last_week", compare_with="previous_week")
    )[0]
    for column in ("total_revenue", "total_revenue_previous"):
        assert sum(row[column] or 0 for row in rows) == pytest.approx(total[column])


def test_shares_add_up_and_are_refused_for_rates():
    by_group = dict(group_by=["dim_visitor.visitor_group"], show_share=True)
    answer = tools.query_metric(["total_revenue", "sessions"], "all", **by_group)
    assert answer["rows"][0]["visitor_group"] == "Other"
    assert answer["rows"][1]["total_revenue_share"] == "41.3%"
    assert sum(row["sessions_share"] for row in numbers(answer)) == pytest.approx(1)
    for metric in ("bounce_rate", "users"):
        with pytest.raises(Refused, match="makes no sense"):
            tools.query_metric([metric], "all", **by_group)


def test_not_bought_follows_the_rules_of_the_report():
    answer = tools.query_metric(
        ["total_add_to_carts"],
        "last_month",
        group_by=["dim_product.product_name"],
        metric_filters=[MetricFilter(metric="total_units_sold", operator="=", value=0)],
        order_by="total_add_to_carts",
    )
    first = numbers(answer)[0]
    assert answer["row_count"] == 14 and first["lifetime_units_sold"] == 11
    assert min(row["total_product_views"] for row in numbers(answer)) >= 50


def test_referral_is_also_given_without_the_google_site():
    by_channel = dict(group_by=["dim_channel.channel_grouping"])
    notes = tools.query_metric(["conversion_rate", "orders"], "last_month", **by_channel)["notes"]
    assert any("conversion rate 0.42%, orders 13" in note for note in notes)
    other = Filter(column="dim_visitor.visitor_group", values=["Other"])
    answer = tools.query_metric(["orders"], "last_month", filters=[other], **by_channel)
    assert not any("Google site" in note for note in answer["notes"])


def test_the_weekly_summary_has_the_numbers_of_the_report():
    answer = tools.weekly_summary()
    first = answer["highlights"]["Key numbers"]
    assert answer["week"] == "2017-02-20 to 2017-02-26"
    assert (first["total_revenue"], first["total_revenue_change"]) == ("$25,145.27", "-42.1%")
    assert any("changes by -1.6%" in note for note in answer["notes"])
    results = [tools.RESULTS[result_id]["rows"] for result_id in answer["result_ids"]]
    assert [len(rows) for rows in results] == [1, 7, 1, 5, 10]
    _, channels, step, *_ = answer["highlights"].items()
    changed = [row["channel_grouping"] for row in channels[1]]
    assert changed == ["Direct", "Display", "Referral"]
    assert "view to cart" in step[0] and step[1]["view_to_cart_rate"] == "26.33%"
    assert tools.RESULTS[answer["result_ids"][3]]["title"] == "Top 5 categories"


def test_any_day_finds_its_week_and_names_its_peak_day():
    answer = tools.weekly_summary(date(2016, 12, 7))
    assert answer["week"] == "2016-12-05 to 2016-12-11"
    for notes in (answer["notes"], tools.RESULTS[answer["result_ids"][0]]["notes"]):
        assert sum(note.startswith("2016-12-05 had 1.5 times") for note in notes) == 1


@pytest.mark.parametrize("day", [date(2016, 11, 2), date(2016, 11, 9), date(2017, 2, 28)])
def test_a_summary_without_two_complete_weeks_has_no_change(day):
    answer = tools.weekly_summary(day)
    assert any("incomplete" in note for note in answer["notes"])
    assert "total_revenue_change" not in answer["highlights"]["Key numbers"]


def test_a_mistake_in_free_sql_is_explained():
    with pytest.raises(Refused, match="date_key"):
        tools.run_readonly_sql("select date_key from dim_product")


def test_renamed_products_are_not_called_unsold():
    answer = tools.query_metric(
        ["total_product_views"],
        "all",
        group_by=["dim_product.product_name"],
        metric_filters=[
            MetricFilter(metric="total_units_sold", operator="=", value=0),
            MetricFilter(metric="total_product_views", operator=">", value=0),
        ],
    )
    assert answer["row_count"] == 27 and "Yoga Mat" not in str(answer["rows"])
    assert "10 products sold under another name are left out." in answer["notes"]
    known = gold.run(
        "select count(distinct product_name) from dim_product where list_contains(?, product_name)",
        [query.renamed_products()],
    )[1][0][0]
    assert known == 10


def test_a_group_that_is_missing_before_has_no_change():
    answer = tools.query_metric(
        ["sessions"],
        "last_month",
        group_by=["dim_channel.campaign"],
        compare_with="previous_month",
    )
    new = [row for row in numbers(answer) if row["sessions_previous"] is None]
    assert new and all(row["sessions_change"] is None for row in new)


# The form -------------------------------------------------------------------


def test_last_month_and_last_week_come_from_the_data():
    assert tools.query_metric(["orders"], "last_month")["dates"] == "2017-02-01 to 2017-02-28"
    assert tools.query_metric(["orders"], "last_week")["dates"] == "2017-02-20 to 2017-02-26"


def test_the_change_without_the_large_order_is_calculated_by_our_code():
    answer = tools.query_metric(["total_revenue"], "last_month", compare_with="previous_month")
    assert answer["rows"][0]["total_revenue_change"] == "+9.3%"
    assert answer["notes"][0].startswith("This period") and "$98,252.10" in answer["notes"][0]
    assert any("changes by -7.5%" in note for note in answer["notes"])


def test_the_note_says_which_week_has_the_large_order():
    answer = tools.query_metric(["total_revenue"], "last_week", compare_with="previous_week")
    assert answer["notes"][0].startswith("The period before (2017-02-13 to 2017-02-19)")
    assert "changes by -1.6%" in answer["notes"][1]


def test_an_incomplete_week_is_not_compared():
    answer = tools.query_metric(
        ["sessions"], "dates", date(2017, 2, 27), date(2017, 3, 5), compare_with="previous_week"
    )
    assert "compared_with" not in answer
    assert any("only 2 of 7 days" in note for note in answer["notes"])


@pytest.mark.parametrize("column", ["week_start", "week_label", "iso_week"])
@pytest.mark.parametrize(
    "start, end",
    [
        (date(2016, 12, 1), date(2016, 12, 31)),  # Both ends are cut.
        (date(2016, 12, 5), date(2016, 12, 18)),  # Two full weeks.
        (date(2016, 12, 7), date(2016, 12, 9)),  # Three days of one week.
        (date(2016, 11, 1), date(2017, 2, 28)),  # The data itself starts and ends in a week.
    ],
)
def test_every_cut_week_is_named_with_its_days(column, start, end):
    notes = tools.query_metric(["orders"], "dates", start, end, [f"dim_date.{column}"])["notes"]
    counted = gold.run(
        "select date_trunc('week', session_date)::date, count(distinct session_date)"
        " from fct_sessions where session_date between ? and ? group by 1 order by 1",
        [start, end],
    )[1]
    cut = [f"The week {week} to {week + timedelta(6)}" for week, days in counted if days < 7]
    found = [note for note in notes if "incomplete here" in note]
    assert [note.split(" is incomplete")[0] for note in found] == cut
    for (_, days), note in zip([row for row in counted if row[1] < 7], found):
        assert f"only {days} of 7 days" in note


def test_the_order_can_be_written_with_or_without_the_table():
    form = dict(metrics=["orders"], period="all", group_by=["dim_date.week_label"])
    short = tools.query_metric(**form, order_by="week_label", order="lowest")
    full = tools.query_metric(**form, order_by="dim_date.week_label", order="lowest")
    assert full["rows"] == short["rows"]


def test_the_highest_and_lowest_full_week_are_named_by_our_code():
    form = dict(metrics=["sessions", "bounce_rate"], group_by=["dim_date.week_label"])
    answer = tools.query_metric(period="all", **form)
    (most, week), (least, low_week) = (
        gold.run(
            "select count(*) as visits, date_trunc('week', session_date)::date as week"
            " from fct_sessions group by week having count(distinct session_date) = 7"
            f" order by visits {order} limit 1"
        )[1][0]
        for order in ("desc", "asc")
    )
    assert answer["highest"]["sessions"].startswith(f"{most:,} in {week} to ")
    assert answer["lowest"]["sessions"].startswith(f"{least:,} in {low_week} to ")
    assert "%" in answer["lowest"]["bounce_rate"]
    assert "highest" not in tools.query_metric(["orders"], "all", group_by=["dim_device.browser"])


def test_weeks_by_channel_keep_the_three_biggest_channels_complete():
    """18 weeks of 7 channels are too many rows. The AI sees only the highest and the lowest."""
    week, channel = "dim_date.week_label", "dim_channel.channel_grouping"
    answer = tools.query_metric(["total_revenue"], "all", group_by=[channel, week])
    top = gold.run(
        "select channel_grouping, sum(revenue) from fct_sessions join dim_channel using (channel_key)"
        " group by 1 order by 2 desc nulls last limit 3"
    )[1]
    assert tools.RESULTS[answer["result_id"]]["lines"]["names"] == [name for name, _ in top]
    rows = numbers(answer)
    assert len(rows) == 54 and "54 rows" in answer["rows"]
    for name, revenue in top:
        found = [row["total_revenue"] or 0 for row in rows if row["channel_grouping"] == name]
        assert len(found) == 18 and sum(found) == pytest.approx(float(revenue))
        full = [
            (row["total_revenue"] or 0, row["week_label"])
            for row in rows
            if row["channel_grouping"] == name and "incomplete" not in row["week_label"]
        ]
        low = answer["each_group_on_its_own"][name]["lowest"]["total_revenue"]
        assert low == f"${min(full)[0]:,.2f} in {min(full)[1]}"


@pytest.mark.parametrize("column, first", [("iso_week", "2016-10-31"), ("month", "2016-11")])
def test_numbers_of_weeks_and_months_get_their_year(column, first):
    answer = tools.query_metric(
        ["orders"], "all", group_by=[f"dim_date.{column}"], order_by=column, order="lowest"
    )
    labels = [next(iter(row.values())) for row in answer["rows"]]
    assert labels[0].startswith(first) and labels == sorted(labels)


def test_the_biggest_groups_of_a_rate_are_those_with_the_most_visits():
    country, month = "dim_geography.country", "dim_date.month_label"
    answer = tools.query_metric(["conversion_rate"], "all", group_by=[month, country])
    assert tools.RESULTS[answer["result_id"]]["lines"]["names"][0] == "United States"
    assert len(numbers(answer)) == 12


def test_few_rows_by_time_and_group_stay_complete():
    channel, month = "dim_channel.channel_grouping", "dim_date.month_label"
    answer = tools.query_metric(["orders"], "all", group_by=[month, channel])
    assert len({row["channel_grouping"] for row in numbers(answer)}) > 3
    assert not any("Too many rows" in note for note in answer["notes"])


def test_only_peak_days_of_the_asked_dates_are_named():
    december = ("dates", date(2016, 12, 1), date(2016, 12, 31))
    notes = tools.query_metric(["sessions"], *december, compare_with="previous_month")["notes"]
    assert [note[:10] for note in notes if "1.5 times" in note] == ["2016-12-05", "2016-12-19"]
    assert "about_the_metrics" not in tools.query_metric(["sessions"], "last_month")


def test_categories_have_the_short_names_of_the_report():
    form = dict(metrics=["total_product_revenue"], period="last_month")
    short = tools.query_metric(**form, group_by=["category_short"])["rows"]
    full = tools.query_metric(**form, group_by=["product_category"], order_by="product_category")
    assert {row["category_short"] for row in full["rows"]} == {r["category_short"] for r in short}
    notebooks = Filter(column="dim_product.product_category", values=["Notebooks & Journals"])
    assert tools.query_metric(**form, filters=[notebooks])["rows"] == [
        {"total_product_revenue": "$12,930.51"}
    ]


def test_the_first_place_is_named_for_each_metric():
    form = dict(metrics=["total_revenue", "orders"], period="last_month")
    answer = tools.query_metric(**form, group_by=["channel_grouping"])
    assert answer["first_place"] == {
        "total_revenue": "Direct with $57,663.61",
        "orders": "Referral with 265",
    }
    campaigns = tools.query_metric(["orders"], "last_month", group_by=["campaign"])
    assert "first_place" not in campaigns
    assert "first_place" not in tools.query_metric(**form, group_by=["country"])


def test_unknown_is_never_the_best_campaign():
    campaigns = tools.query_metric(["total_revenue"], "last_month", group_by=["campaign"])
    assert any('"Unknown" means' in note for note in campaigns["notes"])
    channels = tools.query_metric(["orders"], "last_month", group_by=["channel_grouping"])
    assert not any('"Unknown" means' in note for note in channels["notes"])


def test_cut_weeks_are_named_only_for_rows_by_week():
    december = ("dates", date(2016, 12, 1), date(2016, 12, 31))
    by_month = tools.query_metric(["orders"], *december, ["dim_date.month_label"])
    assert not any("incomplete" in note for note in by_month["notes"])


def test_an_incomplete_week_warns_without_a_comparison_too():
    two_days = tools.query_metric(["sessions"], "dates", date(2017, 2, 27), date(2017, 2, 28))
    assert any("only 2 of 7 days" in note for note in two_days["notes"])
    compared = tools.query_metric(
        ["sessions"], "dates", date(2017, 2, 27), date(2017, 2, 28), compare_with="previous_week"
    )
    assert "compared_with" not in compared and "sessions_previous" not in compared["rows"][0]
    for start, end in (
        (date(2017, 2, 20), date(2017, 2, 26)),
        (date(2017, 2, 1), date(2017, 2, 28)),
    ):
        notes = tools.query_metric(["sessions"], "dates", start, end)["notes"]
        assert not any("incomplete" in note for note in notes)


def test_values_are_found_without_exact_capitals():
    united_states = Filter(column="country", values=["united states"])
    rows = numbers(tools.query_metric(["orders"], "last_month", filters=[united_states]))
    assert rows == [{"orders": 690}]


def test_a_value_cannot_break_the_sql():
    attack = Filter(column="country", operator="contains", values=["x') or 1=1 --"])
    assert numbers(tools.query_metric(["orders"], "all", filters=[attack])) == [{"orders": None}]


def test_the_shown_sql_gives_the_same_numbers():
    answer = tools.query_metric(
        ["sessions"],
        "last_month",
        group_by=["dim_device.device_category"],
        filters=[Filter(column="country", operator="!=", values=["Côte d’Ivoire", "India"])],
        metric_filters=[MetricFilter(metric="sessions", operator=">", value=10)],
    )
    shown = gold.run(tools.explain_result(answer["result_id"])["sql"])[1]
    assert [row[1] for row in shown] == [row["sessions"] for row in numbers(answer)]


@pytest.mark.parametrize(
    "form, message",
    [
        (dict(metrics=["profit"], period="all"), "There is no metric profit"),
        (dict(metrics=["revenue_change"], period="all"), "compare_with"),
        (dict(metrics=["orders", "total_units_sold"], period="all"), "different tables"),
        (
            dict(
                metrics=["orders"],
                period="dates",
                start_date=date(2016, 8, 1),
                end_date=date(2016, 8, 31),
            ),
            "The data covers 2016-11-01 to 2017-02-28",
        ),
        (
            dict(metrics=["orders"], period="all", group_by=["dim_channel.chanel_grouping"]),
            "channel_grouping",
        ),
        (
            dict(metrics=["orders"], period="all", group_by=["dim_product.product_name"]),
            "has no column",
        ),
        (
            dict(metrics=["orders"], period="all", group_by=["fct_sessions.visitor_key"]),
            "has no column",
        ),
        (
            dict(
                metrics=["orders"],
                period="all",
                filters=[Filter(column="country", values=["Untied States"])],
            ),
            "Closest: United States",
        ),
        (
            dict(metrics=["orders"], period="all", compare_with="previous_month"),
            "one full calendar month",
        ),
        (
            dict(metrics=["orders"], period="all", order_by="revenue; drop table x"),
            "order_by must be",
        ),
    ],
)
def test_a_wrong_form_is_refused_with_help(form, message):
    with pytest.raises(Refused, match=message):
        tools.query_metric(**form)


def test_the_other_tools():
    assert len(tools.list_metrics()) == len(PLAIN)
    assert "dim_channel.channel_grouping" in tools.describe_dataset("dim_channel")["columns"]
    assert "Referral" in tools.describe_dataset("dim_channel", "channel_grouping")["values"]
    assert "visitor_key" not in str(tools.describe_dataset("dim_visitor")["columns"])
    with pytest.raises(Refused, match="no result"):
        tools.explain_result("r0")
    origin = tools.explain_result(tools.query_metric(["orders"], "all")["result_id"])
    assert (
        origin["tables"] == ["fct_sessions"] and origin["data_covers"] == "2016-11-01 to 2017-02-28"
    )
    assert (
        "SUM(fct_sessions.transactions)" in origin["sql"]
        and "ga_analytics" in origin["model_version"]
    )
