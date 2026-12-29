-- The products of an order should add up to the order. On 23 February 2017 Google
-- copied one product's price to every product in the order. The order is right.
{{ config(severity='warn') }}

select
    session_key,
    hit_number,
    orders.transaction_id,
    orders.transaction_revenue,
    sum(products.product_revenue) as product_total
from {{ ref('fct_transactions') }} as orders
join {{ ref('fct_product_events') }} as products using (session_key, hit_number)
where {{ is_selected_date('orders.session_date') }}
    and {{ is_selected_date('products.session_date') }}
group by all
having abs(orders.transaction_revenue - sum(products.product_revenue)) > 0.01
