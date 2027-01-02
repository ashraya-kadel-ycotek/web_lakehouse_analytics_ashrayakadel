-- One row per product per hit. Every row is kept, but products only shown in a
-- list count as 0, and so does the repeat of each purchase that has no revenue.
-- A real product page has no product in Google's data, so it gets its own row at
-- position 0. Its product comes from dim_page.
with products as (
    select
        products.*,
        hits.visitor_key,
        hits.channel_key,
        hits.device_key,
        hits.geography_key,
        hits.page_key,
        hits.action_type,
        hits.action_type = 6 and products.product_revenue is not null as is_sale,
        hits.page_views = 1 as is_page
    from {{ ref('slv_hit_products') }} as products
    join {{ ref('fct_hits') }} as hits using (session_key, hit_number)
    where {{ is_selected_date('products.session_date') }}
        and {{ is_selected_date('hits.session_date') }}
),

product_pages as (
    select hits.*, pages.product_sku
    from {{ ref('fct_hits') }} as hits
    join {{ ref('dim_page') }} as pages using (page_key)
    where {{ is_selected_date('hits.session_date') }}
        and hits.page_views = 1
        and hits.action_type <> 2
        and pages.product_sku <> 'Unknown'
)

select
    session_key,
    hit_number,
    product_position,
    session_date,
    visitor_key,
    channel_key,
    device_key,
    geography_key,
    page_key,
    action_type,
    {{ surrogate_key(['product_sku']) }} as product_key,
    is_impression,
    -- Google repeats some views as an event. Only the page counts.
    (action_type = 2 and is_page and not is_impression)::integer as product_views,
    (action_type = 3 and not is_impression)::integer as add_to_carts,
    is_sale::integer as purchases,
    case when is_sale then product_quantity else 0 end as quantity,
    case when is_sale then product_revenue end as product_revenue
from products

union all

select
    session_key,
    hit_number,
    0 as product_position,
    session_date,
    visitor_key,
    channel_key,
    device_key,
    geography_key,
    page_key,
    action_type,
    {{ surrogate_key(['product_sku']) }} as product_key,
    false as is_impression,
    1 as product_views,
    0 as add_to_carts,
    0 as purchases,
    0 as quantity,
    null as product_revenue
from product_pages
