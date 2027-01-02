"""Turn the chart that the AI asks for into points. Every number comes from the result."""

import re
from datetime import date, timedelta

MAX_BARS = 15
MAX_SERIES = 3


class NoChart(Exception):
    """The chart does not fit the result. The text tells the AI what to change."""


def build(kind: str, x: str | None, y: list[str], result: dict) -> dict:
    """Return what the page draws: the title, the series, and the points with their numbers."""
    data, shown = result["data"], result["rows"]
    if not data:
        raise NoChart("The result has no rows, so there is nothing to draw.")
    columns = list(data[0])
    y = list(dict.fromkeys(y))
    for name in y:
        if name not in columns or not all(is_number(row[name]) for row in data):
            numbers = [c for c in columns if all(is_number(row[c]) for row in data)]
            raise NoChart(f"y has no column {name} with numbers. Use: {', '.join(numbers)}.")
    units = {unit(name, shown) for name in y}
    if len(units) > 1:
        raise NoChart("One chart has one scale. Do not mix money, percent and counts in y.")
    chart = {"type": kind, "unit": units.pop(), "more": None}

    if len(data) == 1:  # Nothing to split by, so each column is a bar of its own.
        if len(y) < 2:
            raise NoChart("One number needs no chart. Answer with text only.")
        points = [
            {"label": name, "values": [data[0][c]], "shown": [shown[0][c]]}
            for c, name in zip(y, series_names(y, result))
        ]
        title = label(y[0]) if is_pair(y) else "Comparison"
        return chart | {"type": "bar", "title": title, "series": [title], "points": points}

    x = x if x in columns else (x or "").split(".")[-1]
    if x not in columns or x in y:
        raise NoChart(f"x must be another column of the result: {', '.join(columns)}.")
    if len({row[x] for row in data}) < len(data):
        if is_time(x) and result.get("lines"):
            return chart | line_for_each_group(kind, x, y, result)
        raise NoChart(f"{x} has the same value in several rows. Group the result only by {x}.")
    if len(y) > MAX_SERIES:
        raise NoChart(f"Use at most {MAX_SERIES} columns in y.")

    by_time = is_time(x)
    if kind == "line" and not by_time:
        raise NoChart("A line is only for time. Use bar.")
    if kind == "bar" and by_time and len(data) > MAX_BARS:
        raise NoChart(f"More than {MAX_BARS} periods do not fit as bars. Use line.")
    if by_time and result.get("more_rows"):
        raise NoChart("The result does not hold all periods. Group by week or month instead.")
    rows = list(zip(data, shown))
    if by_time:
        rows.sort(key=lambda row: (row[0][x] is None, row[0][x]))
    else:  # Biggest first, as in the report.
        rows.sort(key=lambda row: (row[0][y[0]] is None, -(row[0][y[0]] or 0)))
        if len(rows) > MAX_BARS:
            chart["more"] = f"Only the first {MAX_BARS}. The table has more."
            rows = rows[:MAX_BARS]
    return chart | {
        "title": f"{' and '.join(label(c) for c in y if not before(c, y))} by {nice(x)}",
        "series": series_names(y, result),
        "points": [
            point(str(texts[x]), x, result, [row[c] for c in y], [texts[c] for c in y])
            for row, texts in rows
        ],
    }


def line_for_each_group(kind: str, x: str, y: list[str], result: dict) -> dict:
    """Draw time with one line for each of the three biggest groups, chosen by the database."""
    data, shown = result["data"], result["rows"]
    group, names = result["lines"]["column"], result["lines"]["names"]
    if kind != "line" or len(y) > 1:
        raise NoChart(f"Use line with one column in y. Each {group} gets its own line.")
    if result.get("more_rows"):
        raise NoChart("The result does not hold all periods. Group by week or month instead.")
    found = {(str(r[x]), str(r[group])): (r[y[0]], t[y[0]]) for r, t in zip(data, shown)}
    points = []
    for period in sorted({str(row[x]) for row in data}):
        pairs = [found.get((period, name), (None, "no data")) for name in names]
        points.append(point(period, x, result, *map(list, zip(*pairs))))
    others = {str(row[group]) for row in data} - set(names)
    return {
        "title": f"{label(y[0])} by {nice(x)} and {nice(group)}",
        "series": names,
        "points": points,
        "more": "Only the three biggest. The table has all." if others else None,
    }


def point(text: str, x: str, result: dict, values: list, shown: list[str]) -> dict:
    """One place on the chart, with a value for each series."""
    return {
        "label": text,
        "short": short(text) if is_time(x) else None,
        "values": values,
        "shown": shown,
        "incomplete": is_time(x) and is_cut(text, x, result.get("dates")),
    }


def is_time(name: str) -> bool:
    return bool(re.search(r"date|month|week|year|quarter|^day$", name)) and name != "is_weekend"


def is_number(value) -> bool:
    return value is None or (isinstance(value, (int, float)) and not isinstance(value, bool))


def unit(name: str, shown: list[dict]) -> str:
    """Read the unit from the way the numbers are written."""
    text = " ".join(str(row[name]) for row in shown)
    return next((sign for sign in ("$", "%", "points") if sign in text), "")


def label(name: str) -> str:
    return name.replace("_", " ").capitalize()


def nice(column: str) -> str:
    """Write the name of a column for the title, such as week instead of week_label."""
    return label(re.sub("_(label|key|start|grouping)$", "", column)).lower()


def before(name: str, y: list[str]) -> bool:
    """Return whether a column is the same metric of the period before."""
    return name.endswith("_previous") and name.removesuffix("_previous") in y


def is_pair(y: list[str]) -> bool:
    return len(y) == 2 and (before(y[0], y) or before(y[1], y))


def series_names(y: list[str], result: dict) -> list[str]:
    """Two periods of one metric are named by their dates."""
    if is_pair(y) and result.get("compared_with"):
        return [result["compared_with"] if before(name, y) else result["dates"] for name in y]
    return [label(name) for name in y]


def first_day(text: str) -> date | None:
    """Read the day or month that the name of a period starts with."""
    found = re.match(r"(\d{4})-(\d\d)(?:-(\d\d))?", text)
    return date(int(found[1]), int(found[2]), int(found[3] or 1)) if found else None


def short(text: str) -> str:
    """Write a period short enough for the axis."""
    day = first_day(text)
    if not day:
        return text
    return f"{day.day} {day:%b}" if re.match(r"\d{4}-\d\d-\d\d", text) else f"{day:%b %Y}"


def is_cut(text: str, x: str, dates: str | None) -> bool:
    """Return whether the asked dates hold only a part of this week or month."""
    first = first_day(text)
    if not first or not dates or not re.search("week|month", x):
        return False
    next_month = (first.replace(day=1) + timedelta(31)).replace(day=1)
    last = first + timedelta(6) if "week" in x else next_month - timedelta(1)
    start, end = map(date.fromisoformat, dates.split(" to "))
    return first < start or last > end
