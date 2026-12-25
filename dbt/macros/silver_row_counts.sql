{#- Print one JSON line with the expected (Bronze) and loaded (Silver) rows of a
    date. The pipeline stores these numbers in control.load_audit. -#}
{% macro silver_row_counts() %}
    {%- set query -%}
        with bronze as (
            select
                count(*) as slv_sessions,
                sum(len(hits)) as slv_hits,
                sum(list_sum(list_transform(hits, lambda hit: len(hit.product))))
                    as slv_hit_products
            from {{ source('ga_raw', 'ga_sessions') }}
            where {{ is_selected_date('_source_date') }}
        ),

        counts as (
            {% for table in ['slv_sessions', 'slv_hits', 'slv_hit_products'] %}
            select
                '{{ table }}' as table_name,
                (select {{ table }}::bigint from bronze) as expected_rows,
                count(*) as loaded_rows,
                min(_batch_id) as batch_id,
                count(distinct _bronze_ingested_at) as bronze_versions,
                min(_bronze_ingested_at) as bronze_ingested_at
            from {{ ref(table) }}
            where {{ is_selected_date('session_date') }}
            {{ 'union all' if not loop.last }}
            {% endfor %}
        )

        select json_group_object(table_name, counts)::varchar from counts
    {%- endset -%}
    {{ print('ROW_COUNTS=' ~ run_query(query).rows[0][0]) }}
{% endmacro %}
