-- Every daily summary adds up to its fact.
with facts as (
    select
        session_date,
        count(*) filter (where visits = 1) as sessions,
        sum(bounces) as bounces,
        sum(pageviews) as pageviews,
        sum(transactions) as transactions,
        sum(revenue) as revenue,
        count(*) filter (where has_product_view) as view_sessions,
        count(*) filter (where has_add_to_cart) as cart_sessions,
        count(*) filter (where has_checkout) as checkout_sessions,
        count(*) filter (where has_purchase) as purchase_sessions
    from {{ ref('fct_sessions') }}
    where {{ is_selected_date('session_date') }}
    group by 1
),

products as (
    select
        session_date,
        sum(product_views) as product_views,
        sum(add_to_carts) as add_to_carts,
        sum(purchases) as purchases,
        sum(quantity) as quantity,
        sum(product_revenue) as product_revenue
    from {{ ref('fct_product_events') }}
    where {{ is_selected_date('session_date') }}
    group by 1
)

-- EXCEPT treats two NULLs as equal, so a missing total must be missing in both.
select 'agg_daily_channel' as problem, session_date
from (
    select session_date, sessions, bounces, pageviews, transactions, purchase_sessions, revenue
    from facts
    except
    select session_date, sum(sessions), sum(bounces), sum(pageviews), sum(transactions),
        sum(purchase_sessions), sum(revenue)
    from {{ ref('agg_daily_channel') }} group by 1
)

union all

select 'agg_funnel_daily', session_date
from (
    select session_date, sessions, view_sessions, cart_sessions, checkout_sessions, purchase_sessions
    from facts
    except
    select session_date, sum(sessions), sum(view_sessions), sum(cart_sessions),
        sum(checkout_sessions), sum(purchase_sessions)
    from {{ ref('agg_funnel_daily') }} group by 1
)

union all

select 'agg_product_daily', session_date
from (
    select * from products
    except
    select session_date, sum(product_views), sum(add_to_carts), sum(purchases),
        sum(quantity), sum(product_revenue)
    from {{ ref('agg_product_daily') }} group by 1
)
