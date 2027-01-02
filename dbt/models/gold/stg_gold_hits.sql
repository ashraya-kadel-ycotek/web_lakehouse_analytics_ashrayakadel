{#- Silver hits with missing page text set to Unknown and the page key added.
    Not stored. -#}
{{ config(materialized='ephemeral') }}

with cleaned as (
    select
        session_key,
        hit_number,
        session_date,
        hit_type,
        is_entrance,
        ecommerce_action_type,
        transaction_id,
        transaction_revenue,
        transaction_tax,
        transaction_shipping,
        {{ unknown('hostname') }} as hostname,
        {{ unknown('page_path') }} as page_path,
        {{ unknown('page_title') }} as page_title,
        {{ unknown('page_path_level_1') }} as page_path_level_1
    from {{ ref('slv_hits') }}
)

select
    *,
    {{ surrogate_key(['hostname', 'page_path']) }} as page_key,
    -- A quick view has Google's own view event, so it is never counted twice.
    hit_type = 'PAGE'
        and coalesce(ecommerce_action_type, 0) <> 2
        and {{ product_page_name('page_path') }} is not null as is_product_page
from cleaned
