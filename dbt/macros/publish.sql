{#- Copy tables from Gold to PostgreSQL, next to the live ones, as <table>_new. One
    transaction: all tables come from the same version of Gold. -#}
{% macro load_new_tables(tables) %}
    {%- do attach_serving() -%}
    {%- set statements = ["begin"] -%}
    {%- for table in tables -%}
        {%- do statements.append("drop table if exists serving.gold." ~ table ~ "_new") -%}
        {#- PostgreSQL has no HUGEINT, the type of a sum, and would store a float. -#}
        {%- set casts = run_query(
            "select column_name || '::bigint as ' || column_name "
            ~ "from information_schema.columns where table_catalog = 'lake' "
            ~ "and table_schema = 'gold' and table_name = '" ~ table ~ "' "
            ~ "and data_type = 'HUGEINT'"
        ).columns[0].values() -%}
        {%- do statements.append(
            "create table serving.gold." ~ table ~ "_new as select *"
            ~ (" replace (" ~ casts | join(", ") ~ ")" if casts)
            ~ " from lake.gold." ~ table
        ) -%}
    {%- endfor -%}
    {%- do statements.append("commit") -%}
    {%- do run_query(statements | join(";\n")) -%}
{% endmacro %}


{#- Fail if a new table has other row counts, or a metric another result, than Gold. -#}
{% macro compare_new_tables(tables, metric_queries) %}
    {%- do attach_serving() -%}
    {%- set checks = {} -%}
    {%- for table in tables -%}
        {%- do checks.update({table: "select count(*) from lake.gold." ~ table}) -%}
    {%- endfor -%}
    {%- do checks.update(metric_queries) -%}

    {%- set problems = [] -%}
    {%- for name, query in checks.items() -%}
        {%- set new_query = modules.re.sub(
            "lake[.]gold[.]([a-z_]+)", "serving.gold.\\1_new", query
        ) -%}
        {%- set gold = run_query(query).columns[0].values() | list -%}
        {%- set new = run_query(new_query).columns[0].values() | list -%}
        {{ print("COMPARE " ~ name ~ ": Gold " ~ gold | join(", ") ~ " | new " ~ new | join(", ")) }}
        {%- if gold != new -%}
            {%- do problems.append(name ~ " differs between Gold and PostgreSQL.") -%}
        {%- endif -%}
    {%- endfor -%}
    {%- if problems -%}
        {{ exceptions.raise_compiler_error(problems | join("\n")) }}
    {%- endif -%}
{% endmacro %}


{% macro attach_serving() %}
    {%- do run_query("attach if not exists '' as serving (type postgres, secret serving_db)") -%}
{% endmacro %}
