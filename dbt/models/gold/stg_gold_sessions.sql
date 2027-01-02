{#- Silver sessions with missing text set to Unknown and the dimension keys added.
    Not stored. Dimensions and facts both use it, so their keys always match. -#}
{{ config(materialized='ephemeral') }}

{% set text_columns = [
    'channel_grouping', 'traffic_source', 'traffic_medium', 'campaign', 'keyword',
    'ad_content', 'device_category', 'browser', 'operating_system', 'continent',
    'sub_continent', 'country', 'region', 'metro', 'city',
] %}

with cleaned as (
    select
        session_key,
        session_date,
        full_visitor_id,
        visit_start_at,
        is_mobile,
        visits,
        pageviews,
        is_bounce,
        time_on_site_seconds,
        transactions,
        total_transaction_revenue,
        is_true_direct,
        came_from_google_site,
        {% for column in text_columns %}
        {{ unknown(column) }} as {{ column }}{{ ',' if not loop.last }}
        {% endfor %}
    from {{ ref('slv_sessions') }}
)

select
    *,
    {{ surrogate_key(['full_visitor_id']) }} as visitor_key,
    {{ surrogate_key(['channel_grouping', 'traffic_source', 'traffic_medium',
        'campaign', 'keyword', 'ad_content']) }} as channel_key,
    {{ surrogate_key(['device_category', 'browser', 'operating_system']) }} as device_key,
    {{ surrogate_key(['country', 'region', 'metro', 'city']) }} as geography_key
from cleaned
