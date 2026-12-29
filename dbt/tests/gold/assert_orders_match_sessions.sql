-- Each session has as many orders as Google counted for it.
with orders as (
    select session_key, count(*) as order_count
    from {{ ref('fct_transactions') }}
    where {{ is_selected_date('session_date') }}
    group by 1
)

select session_key, sessions.transactions, order_count
from {{ ref('fct_sessions') }} as sessions
left join orders using (session_key)
where {{ is_selected_date('sessions.session_date') }}
    and sessions.transactions <> coalesce(order_count, 0)
