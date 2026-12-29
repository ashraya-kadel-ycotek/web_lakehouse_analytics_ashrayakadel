{#- Clean up Silver and Gold: merge small files, remove versions older than a time
    and delete files that no version needs. The data must not change. -#}
{% macro clean_lake(older_than) %}
    {%- set before = lake_contents() -%}
    {{ print('Before: ' ~ lake_size()) }}

    {%- do run_query("call ducklake_merge_adjacent_files('lake')") -%}
    {%- do run_query(
        "call ducklake_expire_snapshots('lake', older_than => timestamptz '" ~ older_than ~ "')"
    ) -%}
    {%- do run_query("call ducklake_cleanup_old_files('lake', cleanup_all => true)") -%}

    {%- if lake_contents() != before -%}
        {{ exceptions.raise_compiler_error("The cleanup changed the data in Silver or Gold.") }}
    {%- endif -%}
    {{ print('After: ' ~ lake_size()) }}
{% endmacro %}


{#- Row count and content hash of every table. -#}
{% macro lake_contents() %}
    {%- set tables = run_query(
        "select table_schema, table_name from information_schema.tables "
        ~ "where table_catalog = 'lake' order by all"
    ).rows -%}
    {%- set contents = [] -%}
    {%- for schema, table in tables -%}
        {%- set row = run_query(
            "select count(*)::varchar, sum(hash(t)::hugeint)::varchar from lake."
            ~ schema ~ "." ~ table ~ " as t"
        ).rows[0] -%}
        {%- do contents.append([schema, table, row[0], row[1]]) -%}
    {%- endfor -%}
    {{ return(contents) }}
{% endmacro %}


{#- Files in use and versions kept, as one line of text. -#}
{% macro lake_size() %}
    {{ return(run_query(
        "select (select sum(file_count) || ' files in use, '"
        ~ " || round(sum(file_size_bytes) / 1e6, 1) || ' MB' from ducklake_table_info('lake'))"
        ~ " || ', ' || (select count(*) from ducklake_snapshots('lake')) || ' versions'"
    ).rows[0][0]) }}
{% endmacro %}
