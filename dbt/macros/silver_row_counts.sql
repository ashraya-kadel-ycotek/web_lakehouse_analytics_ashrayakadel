{#- Print one JSON line with the expected (Bronze) and loaded (Silver) rows of each
    date and table. The pipeline stores these numbers in control.load_audit. -#}
{% macro silver_row_counts() %}
    {%- set query -%}
        with bronze as (
            select
                _source_date as source_date,
                count(*) as slv_sessions,
                sum(len(hits)) as slv_hits,
                sum(list_sum(list_transform(hits, lambda hit: len(hit.product))))
                    as slv_hit_products
            from {{ source('ga_raw', 'ga_sessions') }}
            where {{ is_selected_date('_source_date') }}
            group by 1
        ),

        counts as (
            {% for table in ['slv_sessions', 'slv_hits', 'slv_hit_products'] %}
            select
                bronze.source_date,
                '{{ table }}' as table_name,
                any_value(bronze.{{ table }})::bigint as expected_rows,
                count(loaded.session_key) as loaded_rows,
                min(loaded._batch_id) as batch_id,
                count(distinct loaded._bronze_ingested_at) as bronze_versions,
                min(loaded._bronze_ingested_at) as bronze_ingested_at
            from bronze
            left join {{ ref(table) }} as loaded
                on bronze.source_date = loaded.session_date
            group by 1
            {{ 'union all' if not loop.last }}
            {% endfor %}
        )

        select json_group_array(counts)::varchar from counts
    {%- endset -%}
    {{ print('ROW_COUNTS=' ~ run_query(query).rows[0][0]) }}
{% endmacro %}
