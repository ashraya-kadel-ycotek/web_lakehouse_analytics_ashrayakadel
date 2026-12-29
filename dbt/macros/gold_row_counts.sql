{#- Print one JSON line with the expected (Silver) and loaded (Gold) rows of each
    date and fact, in the same form as silver_row_counts. -#}
{% macro gold_row_counts() %}
    {%- set expected = {
        'fct_sessions': ('slv_sessions', 'count(*)'),
        'fct_hits': ('slv_hits', 'count(*)'),
        'fct_product_events': ('slv_hit_products', 'count(*)'),
        'fct_transactions': ('slv_sessions', 'coalesce(sum(transactions), 0)::bigint'),
    } -%}
    {%- set query -%}
        with counts as (
            {% for fact, (silver_table, expected_rows) in expected.items() %}
            select
                silver.source_date,
                '{{ fact }}' as table_name,
                silver.expected_rows,
                coalesce(gold.loaded_rows, 0) as loaded_rows,
                silver.batch_id,
                silver.bronze_versions,
                silver.bronze_ingested_at
            from (
                select
                    session_date as source_date,
                    {{ expected_rows }} as expected_rows,
                    min(_batch_id) as batch_id,
                    count(distinct _bronze_ingested_at) as bronze_versions,
                    min(_bronze_ingested_at) as bronze_ingested_at
                from {{ ref(silver_table) }}
                where {{ is_selected_date('session_date') }}
                group by 1
            ) as silver
            left join (
                select session_date as source_date, count(*) as loaded_rows
                from {{ ref(fact) }}
                where {{ is_selected_date('session_date') }}
                group by 1
            ) as gold using (source_date)
            {{ 'union all' if not loop.last }}
            {% endfor %}
        )

        select json_group_array(counts)::varchar from counts
    {%- endset -%}
    {{ print('ROW_COUNTS=' ~ run_query(query).rows[0][0]) }}
{% endmacro %}
