-- One row per order: a hit that carries order revenue or product revenue. Google
-- records each order on two hits, and only one of them has the revenue. Never
-- count transaction IDs: two orders can share one.
with product_hits as (
    select distinct session_key, hit_number
    from {{ ref('slv_hit_products') }}
    where {{ is_selected_date('session_date') }}
        and product_revenue is not null
)

select
    hits.session_key,
    hits.hit_number,
    hits.session_date,
    sessions.visitor_key,
    sessions.channel_key,
    sessions.device_key,
    sessions.geography_key,
    hits.transaction_id,
    hits.transaction_revenue,
    hits.transaction_tax,
    hits.transaction_shipping
from {{ ref('stg_gold_hits') }} as hits
join {{ ref('fct_sessions') }} as sessions using (session_key)
left join product_hits
    on hits.session_key = product_hits.session_key
    and hits.hit_number = product_hits.hit_number
where {{ is_selected_date('hits.session_date') }}
    and (hits.transaction_revenue is not null or product_hits.hit_number is not null)
