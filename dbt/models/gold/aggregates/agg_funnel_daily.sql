-- One row per day, channel and device. A session counts at every step it reached,
-- even if it skipped an earlier one.
select
    session_date,
    channel_key,
    device_key,
    count(*) filter (where visits = 1) as sessions,
    count(*) filter (where has_product_view) as view_sessions,
    count(*) filter (where has_add_to_cart) as cart_sessions,
    count(*) filter (where has_checkout) as checkout_sessions,
    count(*) filter (where has_purchase) as purchase_sessions,
    count(*) filter (where has_add_to_cart and has_purchase) as cart_purchase_sessions
from {{ ref('fct_sessions') }}
where {{ is_selected_date('session_date') }}
group by session_date, channel_key, device_key
