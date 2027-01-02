"""Tests of the charts, without an AI and without the containers.

Run from the repository root:
    uv run --no-project --with pytest pytest tests/test_agent_chart.py
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))

from chart import NoChart, build  # noqa: E402


def result(rows: list[dict], shown: list[dict] | None = None, **more) -> dict:
    return {"data": rows, "rows": shown or rows, **more}


CHANNELS = result(
    [
        {"channel": "Email", "revenue": None, "revenue_previous": 5, "revenue_change": None},
        {"channel": "Direct", "revenue": 10, "revenue_previous": 40, "revenue_change": -0.75},
        {"channel": "Social", "revenue": 30, "revenue_previous": 20, "revenue_change": 0.5},
    ],
    [
        {"channel": "Email", "revenue": "no data", "revenue_previous": "$5", "revenue_change": "-"},
        {
            "channel": "Direct",
            "revenue": "$10",
            "revenue_previous": "$40",
            "revenue_change": "-75%",
        },
        {
            "channel": "Social",
            "revenue": "$30",
            "revenue_previous": "$20",
            "revenue_change": "+50%",
        },
    ],
    dates="2017-02-20 to 2017-02-26",
    compared_with="2017-02-13 to 2017-02-19",
)


def weeks(*labels: str, dates="2016-12-01 to 2016-12-31") -> dict:
    return result([{"week_label": name, "visits": 7} for name in labels], dates=dates)


def test_two_periods_become_two_bars_biggest_first():
    chart = build("bar", "channel", ["revenue", "revenue_previous"], CHANNELS)
    assert [point["label"] for point in chart["points"]] == ["Social", "Direct", "Email"]
    assert chart["points"][0]["values"] == [30, 20] and chart["unit"] == "$"
    assert chart["points"][2]["shown"] == ["no data", "$5"]
    assert chart["series"] == ["2017-02-20 to 2017-02-26", "2017-02-13 to 2017-02-19"]


def test_a_negative_change_stays_negative_and_comes_last():
    chart = build("bar", "dim_channel.channel", ["revenue_change"], CHANNELS)
    assert [point["values"][0] for point in chart["points"]] == [0.5, -0.75, None]
    assert chart["points"][1]["shown"] == ["-75%"] and chart["unit"] == "%"


def test_time_stays_in_order_and_cut_weeks_are_marked():
    labels = ["2016-12-26 to 2017-01-01", "2016-11-28 to 2016-12-04", "2016-12-05 to 2016-12-11"]
    points = build("line", "week_label", ["visits"], weeks(*labels))["points"]
    assert [point["short"] for point in points] == ["28 Nov", "5 Dec", "26 Dec"]
    assert [point["incomplete"] for point in points] == [True, False, True]


def test_each_group_gets_its_own_line_and_a_missing_value_is_a_gap():
    rows = [
        {"month_label": "2017-02 (February)", "channel": "Direct", "v": 4},
        {"month_label": "2017-01 (January)", "channel": "Social", "v": 1},
        {"month_label": "2017-01 (January)", "channel": "Direct", "v": 3},
        {"month_label": "2017-01 (January)", "channel": "Display", "v": 9},
    ]
    split = result(rows, lines={"column": "channel", "names": ["Direct", "Social"]})
    chart = build("line", "month_label", ["v"], split)
    assert chart["series"] == ["Direct", "Social"] and chart["title"] == "V by month and channel"
    assert [point["values"] for point in chart["points"]] == [[3, 1], [4, None]]
    assert chart["points"][1]["shown"] == [4, "no data"]
    assert chart["more"].startswith("Only the three biggest")
    for kind, y in (("bar", ["v"]), ("line", ["v", "v2"])):
        both = split | {"data": [row | {"v2": 1} for row in rows]}
        both["rows"] = both["data"]
        with pytest.raises(NoChart, match="Use line with one column"):
            build(kind, "month_label", y, both)


@pytest.mark.parametrize("end, incomplete", [("2017-02-28", False), ("2017-02-15", True)])
def test_a_cut_month_is_marked(end, incomplete):
    rows = [
        {"month_label": "2017-01 (January)", "v": 1},
        {"month_label": "2017-02 (February)", "v": 2},
    ]
    points = build("line", "month_label", ["v"], result(rows, dates=f"2017-01-01 to {end}"))[
        "points"
    ]
    assert [point["incomplete"] for point in points] == [False, incomplete]
    assert points[1]["short"] == "Feb 2017"


def test_one_row_shows_its_columns_as_bars():
    row = {"data": CHANNELS["data"][1:2], "rows": CHANNELS["rows"][1:2]}
    chart = build("line", None, ["revenue", "revenue_previous"], CHANNELS | row)
    assert chart["type"] == "bar" and chart["title"] == "Revenue"
    assert [point["values"] for point in chart["points"]] == [[10], [40]]


def test_many_bars_are_cut_and_the_reader_is_told():
    rows = [{"country": f"C{i}", "visits": i} for i in range(40)]
    chart = build("bar", "country", ["visits"], result(rows))
    assert len(chart["points"]) == 15 and chart["points"][0]["values"] == [39]
    assert chart["more"].startswith("Only the first 15")


@pytest.mark.parametrize(
    "kind, x, y, rows, message",
    [
        ("bar", "channel", ["profit"], CHANNELS, "no column profit"),
        ("bar", "channel", ["channel"], CHANNELS, "no column channel with numbers"),
        ("bar", "nothing", ["revenue"], CHANNELS, "x must be"),
        ("bar", "channel", ["revenue", "revenue_change"], CHANNELS, "one scale"),
        ("line", "channel", ["revenue"], CHANNELS, "only for time"),
        ("bar", "channel", ["revenue"], result([]), "no rows"),
        ("bar", None, ["visits"], result([{"visits": 7}]), "One number"),
        ("bar", "a", ["v"], result([{"a": "x", "v": 1}, {"a": "x", "v": 2}]), "several rows"),
        (
            "line",
            "day",
            ["v"],
            result([{"day": 1, "v": 1}, {"day": 2, "v": 1}], more_rows="50"),
            "all",
        ),
        ("bar", "day", ["v"], result([{"day": i, "v": 1} for i in range(16)]), "Use line"),
    ],
)
def test_a_chart_that_does_not_fit_is_refused(kind, x, y, rows, message):
    with pytest.raises(NoChart, match=message):
        build(kind, x, y, rows)
