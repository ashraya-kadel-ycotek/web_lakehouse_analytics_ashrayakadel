-- Counts and money can never be negative, and Google records these flags only as
-- 1 or NULL. Odd quantities are covered by warn_quantity_outliers.
select 'session' as record, session_key, null as hit_number, null as product_position
from {{ ref('slv_sessions') }}
where {{ is_selected_date('session_date') }}
    and (
        bounces <> 1
        or new_visits <> 1
        or visit_number < 1
        or hits < 1
        or pageviews < 0
        or time_on_site_seconds < 0
        or transactions < 1
        or transaction_revenue < 0
        or total_transaction_revenue < 0
    )

union all

select 'hit', session_key, hit_number, null
from {{ ref('slv_hits') }}
where {{ is_selected_date('session_date') }}
    and (
        hit_number < 1
        or time_offset_ms < 0
        or transaction_revenue < 0
        or transaction_tax < 0
        or transaction_shipping < 0
    )

union all

select 'product', session_key, hit_number, product_position
from {{ ref('slv_hit_products') }}
where {{ is_selected_date('session_date') }}
    and (product_price < 0 or product_revenue < 0)
