-- Unusual quantities are kept and flagged. Review them before using quantity.
{{ config(severity='warn') }}

select session_key, hit_number, product_position, product_sku, product_quantity
from {{ ref('slv_hit_products') }}
where {{ is_selected_date('session_date') }}
    and is_quantity_outlier
