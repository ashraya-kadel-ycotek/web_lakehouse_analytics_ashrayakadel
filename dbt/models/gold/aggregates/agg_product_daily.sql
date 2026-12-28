-- One row per day and product. Products only shown in a list are left out.
select
    session_date,
    product_key,
    sum(product_views) as product_views,
    sum(add_to_carts) as add_to_carts,
    sum(purchases) as purchases,
    sum(quantity) as quantity,
    sum(product_revenue) as product_revenue
from {{ ref('fct_product_events') }}
where {{ is_selected_date('session_date') }}
    and not is_impression
group by session_date, product_key
