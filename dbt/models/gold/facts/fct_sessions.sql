-- One row per session. The headline revenue lives here and only here.
with hits as (
    select
        session_key,
        bool_or(ecommerce_action_type = 2 or is_product_page) as has_product_view,
        bool_or(ecommerce_action_type = 3) as has_add_to_cart,
        bool_or(ecommerce_action_type = 5) as has_checkout,
        max(page_key) filter (where is_entrance) as landing_page_key
    from {{ ref('stg_gold_hits') }}
    where {{ is_selected_date('session_date') }}
    group by session_key
)

select
    session_key,
    session_date,
    visitor_key,
    channel_key,
    device_key,
    geography_key,
    coalesce(
        landing_page_key, {{ surrogate_key(["'Unknown'", "'Unknown'"]) }}
    ) as landing_page_key,

    visits,
    coalesce(pageviews, 0) as pageviews,
    is_bounce::integer as bounces,
    time_on_site_seconds,
    coalesce(transactions, 0) as transactions,
    -- No sale is 0. A sale without an amount stays NULL: it is not known.
    case when transactions is null then 0 else total_transaction_revenue end as revenue,

    coalesce(has_product_view, false) as has_product_view,
    coalesce(has_add_to_cart, false) as has_add_to_cart,
    coalesce(has_checkout, false) as has_checkout,
    coalesce(transactions > 0, false) as has_purchase,
    is_true_direct
from {{ ref('stg_gold_sessions') }}
left join hits using (session_key)
where {{ is_selected_date('session_date') }}
