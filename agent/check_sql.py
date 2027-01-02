"""Check the free SQL of the AI. DuckDB's own parser reads it, so the check and the
database can never understand a query in different ways."""

import json

import duckdb

from gold import Refused

# Everything else is refused, also functions that do not exist yet.
FUNCTIONS = set(
    """
    count count_star sum avg min max median mode stddev corr any_value arg_max arg_min
    count_if bool_or bool_and string_agg quantile_cont quantile_disc approx_count_distinct
    row_number rank dense_rank percent_rank ntile lag lead first_value last_value
    round floor ceil abs sign greatest least sqrt ln power
    date_trunc date_part date_diff date_add date_sub make_date last_day strftime
    year quarter month week isoweek day dayofweek isodow dayname monthname
    to_days to_weeks to_months to_years
    lower upper trim ltrim rtrim length replace split_part concat concat_ws substring
    left right contains starts_with ends_with regexp_matches regexp_extract regexp_replace
    list_value unnest
    """.split()
)
FORBIDDEN = {
    "TABLE_FUNCTION": "Functions in FROM, such as read_csv, are not allowed.",
    "SHOW_REF": "Use describe_dataset to see tables and columns.",
    "RECURSIVE_CTE_NODE": "Recursive queries are not allowed.",
}


def check_sql(sql: str, tables: set[str]) -> set[str]:
    """Raise Refused unless this is one SELECT on the tables. Return the tables it reads."""
    parsed = json.loads(
        duckdb.connect().execute("select json_serialize_sql(?)", [sql]).fetchone()[0]
    )
    if parsed["error"]:
        if parsed["error_type"] == "parser":
            raise Refused(f"The SQL has an error: {parsed['error_message']}")
        raise Refused("Only one SELECT is allowed.")
    if len(parsed["statements"]) != 1:
        raise Refused("Only one SELECT is allowed.")

    parts = list(_parts(parsed))
    own_names = {entry["key"] for part in parts for entry in part.get("cte_map", {}).get("map", [])}
    if clash := {name for name in own_names if name.startswith(("duckdb_", "pg_", "sqlite_"))}:
        raise Refused(f"Use another name than {', '.join(sorted(clash))}.")

    used = set()
    for part in parts:
        if reason := FORBIDDEN.get(str(part.get("type"))):
            raise Refused(reason)
        if part.get("at_clause"):
            raise Refused("Only the current version of the data can be read.")
        if part.get("type") == "BASE_TABLE":
            used |= _table(part, tables, own_names)
        name = part.get("function_name")
        if name and name not in FUNCTIONS and not part.get("is_operator"):
            raise Refused(f"The function {name} is not allowed.")
    if not used:
        raise Refused("The query reads no table.")
    return used


def _parts(node):
    """Return every part of the parsed query, at any depth."""
    if isinstance(node, dict):
        yield node
        node = list(node.values())
    if isinstance(node, list):
        for child in node:
            yield from _parts(child)


def _table(part: dict, tables: set[str], own_names: set[str]) -> set[str]:
    place, name = (part["catalog_name"], part["schema_name"]), part["table_name"]
    if place == ("", "") and name in own_names:
        return set()
    if name in tables and place in {("", ""), ("", "gold"), ("lake", "gold")}:
        return {name}
    full_name = ".".join(text for text in (*place, name) if text)
    raise Refused(f"{full_name} is not a table of Gold. Tables: {', '.join(sorted(tables))}")
