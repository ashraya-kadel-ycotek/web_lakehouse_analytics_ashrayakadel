"""Turn the form of query_metric into SQL. Formulas and links come only from the Ossie file."""

import difflib
import re
from datetime import date, timedelta
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel

from gold import MAX_ROWS, Refused, run
from semantic_layer.model import MODEL_FILE, load_model

# Orders from this amount are named, when the answer is about revenue.
LARGE_ORDER = 5000


class Filter(BaseModel):
    """Only rows where a column has one of the values, or none of them, or contains a text."""

    column: str
    operator: Literal["=", "!=", "contains"] = "="
    values: list[str]


class MetricFilter(BaseModel):
    """Only rows where a metric reaches a number. A share of 2% is 0.02."""

    metric: str
    operator: Literal["=", ">", ">=", "<", "<="]
    value: float


# The Ossie file -------------------------------------------------------------


@lru_cache(maxsize=1)
def _model(changed_at: float) -> dict:
    model = load_model()
    return {
        "ai": model["ai_context"],
        "metrics": {metric["name"]: metric for metric in model["metrics"]},
        "links": {(link["from"], link["to"]): link for link in model["relationships"]},
        "tables": {table["name"]: table for table in model["datasets"]},
        "columns": {
            table["name"]: {
                field["name"]: field
                for field in table["fields"]
                if not field.get("extended_metadata", {}).get("hidden")
            }
            for table in model["datasets"]
        },
    }


def ossie() -> dict:
    """Return the Ossie model. A changed file is read again."""
    return _model(MODEL_FILE.stat().st_mtime)


def fact_of(metric: str) -> str:
    """Return the fact table that a metric is calculated from."""
    return re.search(r"\b(fct_\w+)\.", ossie()["metrics"][metric]["expression"]["sql"])[1]


def can_have_share(metric: str) -> bool:
    """A share of the total makes sense for sums and counts, but not for rates or users."""
    formula = ossie()["metrics"][metric]["expression"]["sql"].upper()
    return "/" not in formula and "DISTINCT" not in formula


def renamed_products() -> list[str]:
    """Products that look unsold, but were sold under another name. The list is in Ossie."""
    return notes_of("total_units_sold").split("similar name: ")[1].rstrip(".").split("; ")


def notes_of(name: str) -> str | None:
    return ossie()["metrics"].get(name, {}).get("ai_context", {}).get("instructions")


def similar(name: str, known) -> str:
    close = difflib.get_close_matches(name.lower(), list(known), n=3, cutoff=0.5)
    return f" Did you mean {' or '.join(close)}?" if close else ""


# Checking the form ----------------------------------------------------------


def check_metrics(names: list[str]) -> str:
    """Raise Refused for a metric we do not have. Return the fact table of all of them."""
    metrics = ossie()["metrics"]
    if not names:
        raise Refused("Name at least one metric. Use list_metrics to see them.")
    for name in names:
        if name.endswith("_change"):
            raise Refused(f"Use the plain metric instead of {name}, with compare_with.")
        if name not in metrics:
            raise Refused(f"There is no metric {name}.{similar(name, metrics)} See list_metrics.")
    facts = {fact_of(name) for name in names}
    if len(facts) > 1:
        raise Refused(
            "These metrics come from different tables. Ask for them in separate calls: "
            + "; ".join(
                f"{fact}: {', '.join(n for n in names if fact_of(n) == fact)}"
                for fact in sorted(facts)
            )
        )
    return facts.pop()


def check_column(name: str, fact: str) -> str:
    """Return table.column, when the fact table can be split or filtered by it."""
    model = ossie()
    known = [
        f"{table}.{column}"
        for table, columns in model["columns"].items()
        if table == fact or (fact, table) in model["links"]
        for column in columns
    ]
    if name in known:
        return name
    same_end = [full for full in known if full.split(".")[1] == name.split(".")[-1]]
    if len(same_end) == 1:
        return same_end[0]
    hint = f" Did you mean {' or '.join(same_end)}?" if same_end else similar(name, known)
    raise Refused(f"{fact} has no column {name}.{hint} See describe_dataset.")


def check_values(filter_: Filter, column: str) -> list[str]:
    """Return the values as they are written in the data. Raise Refused for an unknown one."""
    table, short = column.split(".")
    if filter_.operator == "contains" or table.startswith("fct_"):
        return filter_.values
    found = []
    for value in filter_.values:
        _, exact, _ = run(
            f"select distinct {column}::varchar from {table} where lower({column}::varchar) = lower(?)",
            [value],
        )
        if not exact:
            _, close, _ = run(
                f"select distinct {column}::varchar as value from {table} where {column} is not null"
                " order by jaro_winkler_similarity(lower(value), lower(?)) desc, value limit 3",
                [value],
            )
            raise Refused(
                f"{short} has no value '{value}'. Closest: {', '.join(c[0] for c in close)}"
            )
        found += [row[0] for row in exact]
    return found


def loaded_dates() -> tuple[date, date]:
    return run("select min(session_date), max(session_date) from fct_sessions")[1][0]


def find_dates(period: str, start: date | None, end: date | None) -> tuple[date, date, list[str]]:
    """Turn the period into dates, counted from the newest loaded date and not from today."""
    first, last = loaded_dates()
    if period == "all":
        return first, last, []
    if period == "last_month":
        end = last if (last + timedelta(1)).day == 1 else last.replace(day=1) - timedelta(1)
        return end.replace(day=1), end, []
    if period == "last_week":
        week = run("select max(week_start) from dim_date where is_complete_week")[1][0][0]
        return week, week + timedelta(6), []
    if not start or not end or start > end:
        raise Refused("Give a start_date and an end_date, or another period.")
    if end < first or start > last:
        raise Refused(f"There is no data from {start} to {end}. The data covers {first} to {last}.")
    if start < first or end > last:
        return (
            max(start, first),
            min(end, last),
            [f"Only {first} to {last} is loaded, so the period was cut."],
        )
    return start, end, []


def find_previous(kind: str, start: date, end: date, asked_end: date) -> tuple[date, date] | str:
    """Return the dates to compare with, or the reason why no comparison is possible."""
    first, newest = loaded_dates()
    if kind == "previous_month":
        if start.day != 1 or (end + timedelta(1)).day != 1 or start.month != end.month:
            raise Refused(
                "previous_month needs one full calendar month, from its first to its last day."
            )
        last_day = start - timedelta(1)
        if last_day < first:
            return f"No comparison: {last_day:%B %Y} is not loaded."
        return last_day.replace(day=1), last_day

    week = run(
        "select week_start, is_complete_week, week_note from dim_date where date_key = ?", [end]
    )[1][0]
    if asked_end not in (week[0] + timedelta(6), newest) or start != max(week[0], first):
        raise Refused("previous_week needs one week, from Monday to Sunday.")
    before = week[0] - timedelta(7)
    complete = run(
        "select bool_and(is_complete_week) from dim_date where week_start = ?", [before]
    )[1][0][0]
    if not week[1] or not complete:
        return week[2]
    return before, before + timedelta(6)


def cut_weeks(groups: list[str], start: date, end: date) -> list[str]:
    """Name the weeks of which the rows hold only some days, when rows are split by week."""
    if not {"dim_date.week_start", "dim_date.week_label"} & set(groups):
        return []
    notes = []
    # Only the first and the last week of a period can be cut.
    for monday in sorted({day - timedelta(day.weekday()) for day in (start, end)}):
        sunday = monday + timedelta(6)
        first, last = max(start, monday), min(end, sunday)
        days = (last - first).days + 1
        if days < 7:
            notes.append(
                f"The week {monday} to {sunday} is incomplete here: only {days} of 7 days"
                f" ({first} to {last}). Do not compare it with full weeks."
            )
    return notes


# Writing the SQL ------------------------------------------------------------


def source(fact, tables, filters, start, end) -> tuple[str, list]:
    """Return FROM, JOIN and WHERE, and the values for the question marks."""
    tables = tables | {item.column.split(".")[0] for item in filters}
    sql = f"from lake.gold.{fact} as {fact}"
    for table in sorted(tables - {fact}):
        link = ossie()["links"][fact, table]
        pairs = zip(link["from_columns"], link["to_columns"], strict=True)
        on = " and ".join(f"{fact}.{a} = {table}.{b}" for a, b in pairs)
        sql += f"\njoin lake.gold.{table} as {table} on {on}"

    sql += f"\nwhere {fact}.session_date between ? and ?"
    values = [start, end]
    for item in filters:
        if item.operator == "contains":
            sql += f" and contains(lower({item.column}::varchar), lower(?))"
            values.append(item.values[0])
        else:
            marks = ", ".join("?" for _ in item.values)
            word = "in" if item.operator == "=" else "not in"
            sql += f" and {item.column}::varchar {word} ({marks})"
            values += item.values
    return sql, values


def select(metrics, fact, groups, filters, start, end) -> tuple[str, list]:
    """Return the SQL of the metrics for one period, and its values."""
    formulas = {name: ossie()["metrics"][name]["expression"]["sql"] for name in metrics}
    tables = {group.split(".")[0] for group in groups}
    tables |= set(re.findall(r"\b(dim_\w+)\.", " ".join(formulas.values())))
    parts = [f"{group} as {name}" for name, group in groups_with_names(groups)]
    parts += [f"{formula} as {name}" for name, formula in formulas.items()]
    sql, values = source(fact, tables, filters, start, end)
    return f"select {', '.join(parts)}\n{sql}" + ("\ngroup by all" if groups else ""), values


def biggest(group: str, metric: str, fact, filters, start, end) -> list[str]:
    """Return the three biggest values of a column, for a chart with one line for each."""
    formula = ossie()["metrics"][metric]["expression"]["sql"]
    if not can_have_share(metric):
        formula = "count(*)"  # The highest rate often belongs to a tiny group.
    tables = {group.split(".")[0], *re.findall(r"\b(dim_\w+)\.", formula)}
    sql, values = source(fact, tables, filters, start, end)
    sql = f"select {group}::varchar {sql} and {group} is not null group by all"
    return [
        row[0] for row in run(f"{sql} order by {formula} desc nulls last, 1 limit 3", values)[1]
    ]


def groups_with_names(groups: list[str]) -> list[tuple[str, str]]:
    """Name each group by its column, or by table and column when two are the same."""
    short = [group.split(".")[1] for group in groups]
    return [(n if short.count(n) == 1 else g.replace(".", "_"), g) for n, g in zip(short, groups)]


def compare(metrics, groups, now: str, before: str) -> str:
    """Put two periods next to each other. A group that is missing in one has no change."""
    names = [name for name, _ in groups_with_names(groups)]
    parts = [f"coalesce(now.{name}, before.{name}) as {name}" for name in names]
    for name in metrics:
        parts += [
            f"now.{name}",
            f"before.{name} as {name}_previous",
            f"now.{name} - before.{name} as {name}_difference",
            f"(now.{name} - before.{name}) / nullif(before.{name}, 0) as {name}_change",
        ]
    join = "cross join before"
    if names:
        on = " and ".join(f"now.{name} is not distinct from before.{name}" for name in names)
        join = f"full join before on {on}"
    return f"with now as (\n{now}\n), before as (\n{before}\n)\nselect {', '.join(parts)}\nfrom now {join}"


def add_shares(sql: str, metrics: list[str]) -> str:
    """Add the share of each group in the total of all groups."""
    if wrong := [name for name in metrics if not can_have_share(name)]:
        raise Refused(f"A share of the total makes no sense for {', '.join(wrong)}.")
    shares = ", ".join(
        f"{name} / nullif(sum({name}) over (), 0) as {name}_share" for name in metrics
    )
    return f"select *, {shares} from (\n{sql}\n)"


def finish(
    sql: str, metrics, groups, metric_filters, order_by, order, limit, compared
) -> tuple[str, list]:
    """Add the conditions on metrics, the order and the number of rows."""
    names = [name for name, _ in groups_with_names(groups)]
    # The AI often writes table.column here, as in group_by.
    order_by = dict(zip(groups, names)).get(order_by, order_by)
    values = [item.value for item in metric_filters]
    conditions = " and ".join(f"{item.metric} {item.operator} ?" for item in metric_filters)
    by_time = names and re.search(r"date|month|week|year|quarter|^day$", names[0])
    if order_by is None:
        order_by, order = (names[0], "lowest") if by_time else (metrics[0], order)
    if order_by not in [*metrics, *names]:
        raise Refused(f"order_by must be one of: {', '.join([*metrics, *names])}.")
    if order == "biggest_change" and not (compared and order_by in metrics):
        raise Refused("biggest_change needs compare_with, and a metric in order_by.")
    first = (
        f"abs({order_by}_difference) desc"
        if order == "biggest_change"
        else (f"{order_by} {'asc' if order == 'lowest' else 'desc'}")
    )
    rest = "".join(f", {name}" for name in names if name != order_by)
    sql = f"select *, count(*) over () as row_count from (\n{sql}\n)" + (
        f"\nwhere {conditions}" if conditions else ""
    )
    return (
        f"{sql}\norder by {first} nulls last{rest}\nlimit {limit}",
        values,
    )


def large_orders(fact, filters, now, before=None) -> list[str]:
    """Name the very large orders of the selection, and the numbers without them."""
    if fact != "fct_sessions" or any(f.column.startswith(("fct_", "dim_page")) for f in filters):
        return []
    notes, without = [], []
    for name, period in (("This period", now), ("The period before", before)):
        if not period:
            continue
        sql, values = select(["total_revenue", "orders"], fact, [], filters, *period)
        revenue, orders = run(sql, values)[1][0]
        sql, values = source("fct_transactions", set(), filters, *period)
        found = run(
            f"select transaction_revenue, session_date {sql}"
            f" and transaction_revenue >= {LARGE_ORDER} order by 1 desc",
            values,
        )[1]
        rest = (revenue or 0) - sum(amount for amount, _ in found)
        without.append(rest)
        if found:
            listed = " and ".join(f"${amount:,.2f} on {day}" for amount, day in found)
            left = orders - len(found)
            average = f", and the average order value ${rest / left:,.2f}" if left else ""
            notes.append(
                f"{name} ({period[0]} to {period[1]}) has a very large order: {listed}."
                f" Without it, the revenue of this period is ${rest:,.2f}{average}."
            )
    if notes and before and without[1]:
        change = without[0] / without[1] - 1
        notes.append(f"Without very large orders, the revenue changes by {change:+.1%}.")
    return notes


def referral_without_google(metrics, fact, groups, filters, start, end, show) -> list[str]:
    """Give Referral also without the visitors from a Google site, when channels are compared."""
    channel, group = "dim_channel.channel_grouping", "dim_visitor.visitor_group"
    if channel not in groups or group in [*groups, *(item.column for item in filters)]:
        return []
    only = [Filter(column=channel, values=["Referral"]), Filter(column=group, values=["Other"])]
    sql, values = select(metrics, fact, [], [*filters, *only], start, end)
    columns, rows, _ = run(sql, values)
    numbers = ", ".join(
        f"{name.replace('_', ' ')} {show(name, value)}" for name, value in zip(columns, rows[0])
    )
    return [
        "All rows include everybody. Many Referral visitors come from a Google site."
        f" Only the other Referral visitors have: {numbers}."
    ]


def incomplete_week(start: date, end: date) -> list[str]:
    """Warn when the dates are all that we have of one incomplete week."""
    first, last = loaded_dates()
    monday, complete, note = run(
        "select week_start, is_complete_week, week_note from dim_date where date_key = ?", [end]
    )[1][0]
    whole = (max(monday, first), min(monday + timedelta(6), last))
    return (
        [f"{note} Call nothing a rise or a fall."] if not complete and (start, end) == whole else []
    )


def peak_days(periods: list[tuple[date, date] | None]) -> list[str]:
    """Name the days with very many visits, only when they are in one of the periods."""
    days = map(date.fromisoformat, re.findall(r"\d{4}-\d\d-\d\d", notes_of("sessions")))
    return [
        f"{day} had 1.5 times the usual visits of its week, or more."
        for day in days
        if any(period and period[0] <= day <= period[1] for period in periods)
    ]


def readable(sql: str, values: list) -> str:
    """Put the values into the SQL, only to show it. It is never run like this."""
    parts = sql.split("?")
    texts = [
        str(v) if isinstance(v, (int, float)) else "'" + str(v).replace("'", "''") + "'"
        for v in values
    ]
    return "".join(part + text for part, text in zip(parts, [*texts, ""]))
