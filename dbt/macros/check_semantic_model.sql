{#- Compare the columns of the Ossie model with Gold, then run every metric. -#}
{% macro check_semantic_model(columns, metric_queries) %}
    {%- set gold = {} -%}
    {%- for table, column, type in run_query(
        "select table_name, column_name, case "
        ~ "when data_type = 'VARCHAR' then 'String' "
        ~ "when data_type = 'DATE' then 'Date' "
        ~ "when data_type = 'BOOLEAN' then 'Boolean' "
        ~ "when data_type like 'DECIMAL%' then 'Decimal' "
        ~ "when data_type like '%INT' or data_type = 'INTEGER' then 'Integer' "
        ~ "else data_type end from information_schema.columns "
        ~ "where table_catalog = 'lake' and table_schema = 'gold'"
    ).rows -%}
        {%- do gold.setdefault(table, {}).update({column: type}) -%}
    {%- endfor -%}

    {%- set problems = [] -%}
    {%- for table, fields in columns.items() -%}
        {%- for column, type in fields.items() if gold.get(table, {}).get(column) != type -%}
            {%- do problems.append(
                table ~ "." ~ column ~ " is " ~ type ~ " in the Ossie model, but "
                ~ gold.get(table, {}).get(column, "missing") ~ " in Gold."
            ) -%}
        {%- endfor -%}
    {%- endfor -%}
    {%- for table, fields in gold.items() -%}
        {%- for column in fields if column not in columns.get(table, {}) -%}
            {%- do problems.append(table ~ "." ~ column ~ " is not in the Ossie model.") -%}
        {%- endfor -%}
    {%- endfor -%}
    {%- if problems -%}
        {{ exceptions.raise_compiler_error(problems | join("\n")) }}
    {%- endif -%}

    {%- for metric, query in metric_queries.items() -%}
        {%- set values = run_query(query).columns[0].values() -%}
        {%- if values | reject("none") | list | length == 0 -%}
            {{ exceptions.raise_compiler_error("Metric " ~ metric ~ " returns nothing.") }}
        {%- endif -%}
        {{ print("METRIC " ~ metric ~ " = " ~ values | join(", ")) }}
    {%- endfor -%}
{% endmacro %}
