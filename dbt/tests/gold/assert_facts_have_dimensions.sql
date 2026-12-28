-- Every key in a fact or summary exists in its dimension.
{% set links = {
    'session_date': ('dim_date', 'date_key'),
    'visitor_key': ('dim_visitor', 'visitor_key'),
    'channel_key': ('dim_channel', 'channel_key'),
    'device_key': ('dim_device', 'device_key'),
    'geography_key': ('dim_geography', 'geography_key'),
    'landing_page_key': ('dim_page', 'page_key'),
    'page_key': ('dim_page', 'page_key'),
    'action_type': ('dim_ecommerce_action', 'action_type'),
    'product_key': ('dim_product', 'product_key'),
} %}
{% set session_keys = ['session_date', 'visitor_key', 'channel_key', 'device_key', 'geography_key'] %}
{% set tables = {
    'fct_sessions': session_keys + ['landing_page_key'],
    'fct_hits': session_keys + ['page_key', 'action_type'],
    'fct_product_events': session_keys + ['page_key', 'action_type', 'product_key'],
    'fct_transactions': session_keys,
    'agg_daily_channel': ['session_date', 'channel_key', 'device_key'],
    'agg_funnel_daily': ['session_date', 'channel_key', 'device_key'],
    'agg_product_daily': ['session_date', 'product_key'],
} %}

{% for table, keys in tables.items() %}
{% set last_table = loop.last %}
{% for key in keys %}
select '{{ table }}.{{ key }}' as problem, count(*) as row_count
from {{ ref(table) }} as facts
anti join {{ ref(links[key][0]) }} as dimension
    on facts.{{ key }} = dimension.{{ links[key][1] }}
where {{ is_selected_date('facts.session_date') }}
having count(*) > 0
{{ 'union all' if not (last_table and loop.last) }}
{% endfor %}
{% endfor %}
