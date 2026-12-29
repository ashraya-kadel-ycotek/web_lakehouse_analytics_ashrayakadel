-- A product is Unknown only when neither its pages nor its sales name a category.
select products.product_name, sales.product_category
from {{ ref('slv_hit_products') }} as sales
join {{ ref('slv_hits') }} as hits using (session_key, hit_number)
join {{ ref('dim_product') }} as products using (product_sku)
where {{ is_selected_date('sales.session_date') }}
    and hits.ecommerce_action_type = 6
    and {{ unknown('sales.product_category') }} <> 'Unknown'
    and products.product_category = 'Unknown'
    and products.product_name <> 'Unknown'
