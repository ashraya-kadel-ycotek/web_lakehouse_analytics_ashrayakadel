-- The units in the product table equal the sales in the facts, for each product name.
with sales as (
    select products.product_name, sum(events.quantity) as units
    from {{ ref('fct_product_events') }} as events
    join {{ ref('dim_product') }} as products using (product_key)
    group by 1
)

select products.product_name, products.lifetime_units_sold, sales.units
from {{ ref('dim_product') }} as products
left join sales using (product_name)
where products.lifetime_units_sold is distinct from coalesce(sales.units, 0)
