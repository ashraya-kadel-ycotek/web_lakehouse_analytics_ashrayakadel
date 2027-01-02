"""The tools of the AI analyst. They need no AI, and every answer comes from Gold."""

import hashlib
import re
from collections import OrderedDict
from datetime import date, timedelta
from decimal import Decimal
from itertools import count
from typing import Literal

import duckdb

import query
from chart import is_cut, is_time
from check_sql import check_sql
from gold import MAX_ROWS, Refused, run
from query import Filter, MetricFilter
from semantic_layer.model import MODEL_FILE

# The last results, for explain_result, the page and the charts.
RESULTS: OrderedDict[str, dict] = OrderedDict()
KEEP_RESULTS = 200

# A chart with three lines needs more rows than the AI may see: three lines of a month of days.
LINE_ROWS = 100

# Their notes name days and orders of all months. Our code names only those of the asked dates.
DATED = ("sessions", "total_revenue", "average_order_value")

# The report uses these columns. Plain numbers would also put January 2017 before November 2016.
AS_IN_REPORT = {
    "dim_date.iso_week": "dim_date.week_label",
    "dim_date.month": "dim_date.month_label",
    "dim_product.product_category": "dim_product.category_short",
}

# A product that fewer people looked at cannot be called "not bought".
MIN_VIEWS = 50

# The questions of the page "Weekly Summary" in the report.
WEEKLY = {
    "Key numbers": {
        "metrics": [
            "total_revenue",
            "sessions",
            "users",
            "average_order_value",
            "conversion_rate",
            "bounce_rate",
        ],
        "compare_with": "previous_week",
    },
    "Revenue by channel": {
        "metrics": ["total_revenue"],
        "group_by": ["dim_channel.channel_grouping"],
        "compare_with": "previous_week",
    },
    "Steps to an order": {
        "metrics": ["view_to_cart_rate", "cart_to_checkout_rate", "checkout_to_purchase_rate"],
        "compare_with": "previous_week",
    },
    "Top 5 categories": {
        "metrics": ["total_product_revenue"],
        "group_by": ["dim_product.category_short"],
        "limit": 5,
    },
    "Top 10 countries": {
        "metrics": ["sessions", "conversion_rate", "bounce_rate"],
        "group_by": ["dim_geography.country"],
        "limit": 10,
    },
}
_number = count(1)


def list_metrics() -> list[str]:
    """Names, meaning and synonyms of all metrics, for each table they come from."""
    metrics = query.ossie()["metrics"]
    return [
        f"{name} ({query.fact_of(name)}): {metric['description']}"
        f" Synonyms: {', '.join(metric['ai_context']['synonyms'])}"
        for name, metric in metrics.items()
        if not name.endswith("_change")
    ]


def describe_dataset(table: str, column: str | None = None) -> dict:
    """Columns of a table, or the values of one column.

    Args:
        table: for example dim_channel, dim_device, dim_geography, dim_product, dim_date, dim_visitor.
        column: give a column to see its values, such as the names of the channels.
    """
    columns = query.ossie()["columns"]
    if table not in columns:
        raise Refused(f"There is no table {table}. Tables: {', '.join(columns)}")
    if column is None:
        return {
            "table": table,
            "description": query.ossie()["tables"][table]["description"],
            "columns": {
                f"{table}.{name}": field["description"] for name, field in columns[table].items()
            },
        }
    column = column.split(".")[-1]
    if column not in columns[table]:
        raise Refused(f"{table} has no column {column}.{query.similar(column, columns[table])}")
    _, rows, more = run(f"select distinct {column} from {table} order by 1")
    return {
        "column": f"{table}.{column}",
        "values": [show(column, row[0]) for row in rows],
        "more_values": more,
    }


def query_metric(
    metrics: list[str],
    period: Literal["last_month", "last_week", "all", "dates"],
    start_date: date | None = None,
    end_date: date | None = None,
    group_by: list[str] | None = None,
    filters: list[Filter] | None = None,
    compare_with: Literal["previous_month", "previous_week"] | None = None,
    metric_filters: list[MetricFilter] | None = None,
    order_by: str | None = None,
    show_share: bool = False,
    order: Literal["highest", "lowest", "biggest_change"] = "highest",
    limit: int = MAX_ROWS,
) -> dict:
    """The normal way to get numbers. Our code writes the SQL from the semantic model.

    Args:
        metrics: names from list_metrics, all from the same table.
        period: last_month and last_week are the newest complete ones in the data.
            For other periods use dates, with start_date and end_date.
        group_by: at most two columns, as table.column, for example dim_channel.channel_grouping.
        filters: conditions on columns, for example dim_geography.country = United States.
        compare_with: adds the value before, the difference and the change. Also works with group_by.
            previous_month needs one calendar month, previous_week one week from Monday to Sunday.
        show_share: adds the share of each group in the total, in percent. Needs group_by.
        metric_filters: conditions on metrics, for example total_units_sold = 0.
        order_by: a metric or a column of group_by. Without it: by time, or the first metric.
        order: highest or lowest first, or biggest_change first (needs compare_with).
        limit: number of rows, at most 50.
    """
    filters, metric_filters = filters or [], metric_filters or []
    metrics = list(dict.fromkeys([*metrics, *(item.metric for item in metric_filters)]))
    fact = query.check_metrics(metrics)
    groups = [query.check_column(name, fact) for name in group_by or []]
    groups = list(dict.fromkeys(AS_IN_REPORT.get(group, group) for group in groups))
    if order_by:
        full = {name.split(".")[1]: name for name in AS_IN_REPORT}
        order_by = AS_IN_REPORT.get(full.get(order_by.split(".")[-1]), order_by)
    if len(groups) > 2:
        raise Refused("Use at most two columns in group_by.")
    filters = [
        item.model_copy(update={"column": query.check_column(item.column, fact)})
        for item in filters
    ]
    for item in filters:  # "Notebooks & Journals" is a short name, "Home/Office/..." a full one.
        if item.column == "dim_product.product_category" and "/" not in "".join(item.values):
            item.column = "dim_product.category_short"
    filters = [
        item.model_copy(update={"values": query.check_values(item, item.column)})
        for item in filters
    ]
    start, end, notes = query.find_dates(period, start_date, end_date)
    notes += query.cut_weeks(groups, start, end)
    if not compare_with:
        notes += query.incomplete_week(start, end)
    asks_for_unsold = any(
        item.metric == "total_units_sold" and item.operator == "=" and item.value == 0
        for item in metric_filters
    )
    if asks_for_unsold and "dim_product.product_name" in groups:
        # As on the page of the report: enough views, and what was sold in all months.
        if len(groups) == 1:
            groups.append("dim_product.lifetime_units_sold")
            notes.append("lifetime_units_sold of 0 means never sold, above 0 sold at another time.")
        if all(item.metric != "total_product_views" for item in metric_filters):
            enough = MetricFilter(metric="total_product_views", operator=">=", value=MIN_VIEWS)
            metric_filters = [*metric_filters, enough]
            metrics = list(dict.fromkeys([*metrics, enough.metric]))
            notes.append(f"Only products with {MIN_VIEWS} views or more. Fewer say nothing.")
        renamed = query.renamed_products()
        filters.append(Filter(column="dim_product.product_name", operator="!=", values=renamed))
        notes.append(f"{len(renamed)} products sold under another name are left out.")

    sql, values = query.select(metrics, fact, groups, filters, start, end)
    if show_share:
        if not groups or compare_with:
            raise Refused("show_share needs group_by, and works only without compare_with.")
        sql = query.add_shares(sql, metrics)
    previous = None
    if compare_with:
        previous = query.find_previous(compare_with, start, end, end_date or end)
        if isinstance(previous, str):
            notes.append(previous)
            previous = None
        else:
            before, more_values = query.select(metrics, fact, groups, filters, *previous)
            sql, values = query.compare(metrics, groups, sql, before), values + more_values
    limit = max(1, min(limit, MAX_ROWS))
    sql, last_values = query.finish(
        sql, metrics, groups, metric_filters, order_by, order, limit, previous
    )
    values += last_values
    columns, rows, _ = run(sql, values)
    row_count = rows[0][-1] if rows else 0

    # Time and one more column: remember the three biggest groups, for a line each.
    lines = None
    times = [group for group in groups if is_time(group.split(".")[1])]
    if len(groups) == 2 and len(times) == 1 and not previous:
        other = next(group for group in groups if group not in times)
        name = next(name for name, group in query.groups_with_names(groups) if group == other)
        top = query.biggest(other, metrics[0], fact, filters, start, end)
        lines = {"column": name, "names": top}
        by_time = order_by is None or is_time(order_by.split(".")[-1])
        if row_count > limit == MAX_ROWS and by_time and not show_share:
            only = [*filters, Filter(column=other, values=top)]
            sql, values = query.select(metrics, fact, [*times, other], only, start, end)
            limit = LINE_ROWS
            sql, last_values = query.finish(
                sql, metrics, [*times, other], metric_filters, None, order, limit, None
            )
            values += last_values
            columns, rows, _ = run(sql, values, LINE_ROWS)
            row_count = rows[0][-1] if rows else 0
            notes.append(f"Too many rows, so only the three biggest are shown: {', '.join(top)}.")
    columns, rows = columns[:-1], [row[:-1] for row in rows]

    if {"total_revenue", "average_order_value"} & set(metrics):
        notes += query.large_orders(fact, filters, (start, end), previous)
    notes += query.referral_without_google(metrics, fact, groups, filters, start, end, show)
    if "sessions" in metrics:
        notes += query.peak_days([(start, end), previous])
    if any("Unknown" in row[: len(groups)] for row in rows):
        notes.append(
            '"Unknown" means that Google gave no name. Never call it the best: take the next.'
        )
    about = {name: text for name in metrics if name not in DATED and (text := query.notes_of(name))}
    return keep(
        columns,
        rows,
        {
            "dates": f"{start} to {end}",
            **({"compared_with": f"{previous[0]} to {previous[1]}"} if previous else {}),
            "row_count": row_count,
            **(
                {"more_rows": f"Only the first {limit} rows are shown."}
                if row_count > limit
                else {}
            ),
            **first_places(metrics, groups, columns, rows, row_count, previous),
            **extremes(metrics, columns, rows, f"{start} to {end}", row_count, lines),
            "notes": notes,
            **({"about_the_metrics": about} if about else {}),
        },
        {
            "sql": query.readable(sql, values),
            "tables": sorted(set(tables_in(sql))),
            **({"lines": lines} if lines else {}),
        },
    )


def run_readonly_sql(sql: str) -> dict:
    """Only when no metric fits: one SELECT on the tables of Gold. Not a governed metric.

    Args:
        sql: one DuckDB SELECT. Use describe_dataset to see tables and columns.
    """
    tables = check_sql(sql, set(query.ossie()["tables"]))
    try:
        columns, rows, more = run(sql)
    except (duckdb.ProgrammingError, duckdb.DataError) as error:
        # A wrong column or type. The first line says which one.
        raise Refused(f"The SQL has an error. {str(error).splitlines()[0]}") from None
    return keep(
        columns,
        rows,
        {
            "label": "This is not a governed metric. Say so in the answer, and state the dates used.",
            **({"more_rows": f"Only the first {MAX_ROWS} rows are shown."} if more else {}),
        },
        {"sql": sql, "tables": sorted(tables)},
    )


def explain_result(result_id: str) -> dict:
    """How a result was made: SQL, tables, newest data and version of the model.

    Args:
        result_id: the number of a result, as given by query_metric or run_readonly_sql.
    """
    if result_id not in RESULTS:
        raise Refused(
            f"There is no result {result_id}. Newest: {', '.join(list(RESULTS)[-3:]) or 'none'}"
        )
    return {key: value for key, value in RESULTS[result_id].items() if key != "data"}


# Helpers --------------------------------------------------------------------


def weekly_summary(week: date | None = None) -> dict:
    """All numbers of the page "Weekly Summary" of the report, for one week.

    Args:
        week: any day of the week. Without it: the newest complete week.
    """
    if week:
        monday = week - timedelta(week.weekday())
        period = {"period": "dates", "start_date": monday, "end_date": monday + timedelta(6)}
    else:
        period = {"period": "last_week"}
    parts = {title: query_metric(**period, **form) for title, form in WEEKLY.items()}
    for title, part in parts.items():
        RESULTS[part["result_id"]]["title"] = title

    first = parts["Key numbers"]
    notes = [note for part in parts.values() for note in part["notes"]]
    return {
        "week": first["dates"],
        "compared_with": first.get("compared_with", "nothing, see the notes"),
        "notes": list(dict.fromkeys(notes)),
        "highlights": highlights(parts),
        "result_ids": [part["result_id"] for part in parts.values()],
    }


def highlights(parts: dict) -> dict:
    """Pick what the summary talks about, so the AI never has to compare or choose."""
    compared = "compared_with" in parts["Key numbers"]
    channels = list(zip(exact(parts["Revenue by channel"]), parts["Revenue by channel"]["rows"]))
    if compared:
        channels.sort(key=lambda pair: -abs(pair[0]["total_revenue_difference"] or 0))
    steps = exact(parts["Steps to an order"])[0]
    weakest = min(WEEKLY["Steps to an order"]["metrics"], key=lambda name: steps[name] or 0)
    step = weakest.removesuffix("_rate").replace("_", " ")
    shown = parts["Steps to an order"]["rows"][0]
    return {
        "Key numbers": parts["Key numbers"]["rows"][0],
        f"Channels with the {'biggest change' if compared else 'most revenue'}": [
            row for _, row in channels[:3]
        ],
        f"Step where most visitors leave: {step}. This share goes on": {
            name: value for name, value in shown.items() if name.startswith(weakest)
        },
        "Categories that sold best": parts["Top 5 categories"]["rows"][:3],
        "Countries with the most visits": parts["Top 10 countries"]["rows"][:3],
    }


def first_places(metrics, groups, columns, rows, row_count: int, previous) -> dict:
    """Name the first group for each metric, so the AI never has to compare them."""
    known = [row for row in rows if row[0] not in (None, "Unknown")]
    few = 1 < len(known) <= 15 and row_count <= len(rows)
    if len(groups) != 1 or is_time(columns[0]) or len(metrics) < 2 or previous or not few:
        return {}
    found = {}
    for name in metrics:
        place = columns.index(name)
        row = max(known, key=lambda row: -1 if row[place] is None else row[place])
        found[name] = f"{row[0]} with {show(name, row[place])}"
    return {"first_place": found}


def extremes(metrics, columns, rows, dates: str, row_count: int, lines: dict | None) -> dict:
    """Name the highest and the lowest full period, so the AI never has to compare them."""
    time = next((place for place, name in enumerate(columns) if is_time(name)), None)
    if time is None or row_count > len(rows) or not (lines or columns[1] in metrics):
        return {}
    full = [row for row in rows if not is_cut(str(row[time]), columns[time], dates)]

    def of(its_rows: list[tuple]) -> dict:
        found = {"highest": {}, "lowest": {}}
        for name in metrics:
            place = columns.index(name)
            known = [row for row in its_rows if row[place] is not None]
            for word, pick in (("highest", max), ("lowest", min)) if len(known) > 2 else ():
                row = pick(known, key=lambda row: row[place])
                found[word][name] = f"{show(name, row[place])} in {row[time]}"
        return found if found["highest"] else {}

    if not lines:
        return of(full)
    group = columns.index(lines["column"])
    each = {top: of([r for r in full if str(r[group]) == top]) for top in lines["names"]}
    return {"each_group_on_its_own": each}


def exact(part: dict) -> list[dict]:
    """The numbers of a result before they were written as text."""
    return RESULTS[part["result_id"]]["data"]


def keep(columns: list[str], rows: list[tuple], answer: dict, origin: dict) -> dict:
    """Remember a result with its origin. Return what the AI needs to write the answer."""
    result_id = f"r{next(_number)}"
    shown = [{name: show(name, value) for name, value in zip(columns, row)} for row in rows]
    first, last = query.loaded_dates()
    RESULTS[result_id] = {
        "result_id": result_id,
        **{
            key: answer[key]
            for key in ("dates", "compared_with", "label", "notes", "more_rows")
            if key in answer
        },
        **origin,
        "data_covers": f"{first} to {last}",
        "model_version": model_version(),
        "data": [dict(zip(columns, map(plain, row))) for row in rows],
        "rows": shown,  # The same numbers, written as in Power BI.
    }
    if len(RESULTS) > KEEP_RESULTS:
        RESULTS.popitem(last=False)
    if len(shown) > MAX_ROWS:
        shown = f"{len(shown)} rows, shown on the page. Use each_group_on_its_own in your answer."
    return {"result_id": result_id, **answer, "rows": shown or "No rows."}


def model_version() -> str:
    """Name the Ossie model by its content, so every change gives another version."""
    return f"ga_analytics {hashlib.sha256(MODEL_FILE.read_bytes()).hexdigest()[:8]}"


def tables_in(sql: str) -> list[str]:
    return [word.split(".")[2] for word in sql.split() if word.startswith("lake.gold.")]


def plain(value):
    if isinstance(value, Decimal):
        return float(value)
    return value.isoformat() if isinstance(value, date) else value


def show(name: str, value):
    """Write a value as in Power BI, so the AI never has to format or round it."""
    if value is None:
        return "no data"
    if not isinstance(value, (int, float, Decimal)) or isinstance(value, bool):
        return plain(value)
    metric = name
    sign = ""
    for end in ("_previous", "_difference", "_change", "_share"):
        metric = metric.removesuffix(end)
    if metric not in query.ossie()["metrics"]:
        return plain(value)
    if name.endswith("_share"):
        return f"{value:.1%}"
    if name.endswith("_change"):
        return f"{value:+.1%}"
    if name.endswith("_difference"):
        sign = "+" if value > 0 else "-" if value < 0 else ""
        value = abs(value)
    if metric.endswith(("_rate", "_abandonment")):
        return f"{sign}{value * 100:.2f}" + (" points" if name.endswith("_difference") else "%")
    if metric.endswith(("_revenue", "_value")):
        return f"{sign}${value:,.2f}"
    return f"{sign}{value:,.0f}"
