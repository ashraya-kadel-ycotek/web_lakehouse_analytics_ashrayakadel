-- Known source quirks: kept as they are, but reported.
{{ config(severity='warn') }}

with hit_revenue as (
    select session_key, sum(transaction_revenue) as amount
    from {{ ref('slv_hits') }}
    where {{ is_selected_date('session_date') }}
    group by 1
)

select
    session_key,
    transactions,
    total_transaction_revenue,
    hit_revenue.amount as hit_revenue,
    case
        when total_transaction_revenue is null then 'transaction without revenue'
        else 'session and hit revenue differ'
    end as quirk
from {{ ref('slv_sessions') }}
left join hit_revenue using (session_key)
where {{ is_selected_date('session_date') }}
    and transactions is not null
    and (
        total_transaction_revenue is null
        or total_transaction_revenue is distinct from hit_revenue.amount
    )
