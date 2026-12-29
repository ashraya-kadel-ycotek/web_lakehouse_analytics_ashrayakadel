-- Sessions, orders and revenue equal Bronze for each date. Bronze is an exact copy
-- of BigQuery, so this is the guide's reconciliation.
with bronze as (
    select
        _source_date as session_date,
        count(*) filter (where totals.visits = 1) as sessions,
        coalesce(sum(totals.transactions), 0)::bigint as transactions,
        coalesce(sum(totals.totalTransactionRevenue), 0)::hugeint as revenue
    from {{ source('ga_raw', 'ga_sessions') }}
    where {{ is_selected_date('_source_date') }}
    group by 1
),

sessions as (
    select
        session_date,
        count(*) filter (where visits = 1) as sessions,
        sum(transactions)::bigint as transactions,
        (coalesce(sum(revenue), 0) * 1000000)::hugeint as revenue
    from {{ ref('fct_sessions') }}
    where {{ is_selected_date('session_date') }}
    group by 1
)

select 'missing or different in Gold' as problem, *
from (select * from bronze except select * from sessions)
union all
select 'missing or different in Bronze', *
from (select * from sessions except select * from bronze)
