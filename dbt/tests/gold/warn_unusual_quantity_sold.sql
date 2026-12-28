-- Unusual quantities on a sale are kept. Review them before using units sold.
{{ config(severity='warn') }}

select session_key, hit_number, product_position, quantity, product_revenue
from {{ ref('fct_product_events') }}
where {{ is_selected_date('session_date') }}
    and (quantity < 0 or quantity > 1000)
