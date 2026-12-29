-- One row per day, channel and device. Users are left out: they cannot be added up.
select
    session_date,
    channel_key,
    device_key,
    count(*) filter (where visits = 1) as sessions,
    sum(bounces) as bounces,
    sum(pageviews) as pageviews,
    sum(transactions) as transactions,
    count(*) filter (where has_purchase) as purchase_sessions,
    sum(revenue) as revenue
from {{ ref('fct_sessions') }}
where {{ is_selected_date('session_date') }}
group by session_date, channel_key, device_key
