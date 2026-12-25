-- Money is only comparable while every revenue-bearing hit uses one currency.
with hits as (
    select fullVisitorId, visitId, unnest(hits) as hit
    from {{ source('ga_raw', 'ga_sessions') }}
    where {{ is_selected_date('_source_date') }}
)

select fullVisitorId, visitId, hit.hitNumber, hit.transaction.currencyCode
from hits
where hit.transaction.transactionRevenue is not null
    and hit.transaction.currencyCode is distinct from 'USD'
