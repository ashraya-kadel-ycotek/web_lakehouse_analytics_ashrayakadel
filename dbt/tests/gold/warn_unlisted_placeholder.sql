-- Bracketed values and web codes that the unknown macro and dim_product do not
-- handle yet. Decide whether each one is a placeholder or a real value.
{{ config(severity='warn') }}

{% set columns = {
    'dim_channel': ['channel_grouping', 'traffic_source', 'traffic_medium', 'campaign', 'keyword', 'ad_content'],
    'dim_device': ['browser', 'operating_system'],
    'dim_geography': ['country', 'region', 'metro', 'city'],
    'dim_page': ['page_title'],
    'dim_product': ['product_name', 'product_category', 'product_brand'],
} %}

with found as (
    {% for table, names in columns.items() %}
    {% set last_table = loop.last %}
    {% for name in names %}
    select distinct '{{ table }}.{{ name }}' as place, {{ name }} as text_value
    from {{ ref(table) }}
    {{ 'union all' if not (last_table and loop.last) }}
    {% endfor %}
    {% endfor %}
)

select place, text_value
from found
where text_value not in (
    '(direct)', '(none)', '(Other)', '(Remarketing/Content targeting)',
    '(User vertical targeting)', '(automatic matching)', '(content targeting)'
)
    and (
        text_value like '(%)'
        or starts_with(text_value, '$')
        or (place = 'dim_product.product_name' and regexp_matches(text_value, '&[a-zA-Z0-9#]+;'))
    )
