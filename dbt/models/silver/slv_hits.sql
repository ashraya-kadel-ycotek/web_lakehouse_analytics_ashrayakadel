-- One row per hit.
with unnested as (
    select
        session_key,
        session_date,
        _batch_id,
        _bronze_ingested_at,
        unnest(hits) as hit
    from {{ ref('stg_ga_sessions') }}
)

select
    session_key,
    -- The source number, not the array position: the two can differ.
    hit.hitNumber::integer as hit_number,
    session_date,
    hit.type as hit_type,
    hit.time as time_offset_ms,

    hit.page.hostname as hostname,
    hit.page.pagePath as page_path,
    hit.page.pageTitle as page_title,
    hit.page.pagePathLevel1 as page_path_level_1,

    -- Google records these flags only as true or NULL.
    coalesce(hit.isEntrance, false) as is_entrance,
    coalesce(hit.isExit, false) as is_exit,

    hit.eCommerceAction.action_type::smallint as ecommerce_action_type,
    hit.transaction.transactionId as transaction_id,
    {{ to_currency('hit.transaction.transactionRevenue') }} as transaction_revenue,
    {{ to_currency('hit.transaction.transactionTax') }} as transaction_tax,
    {{ to_currency('hit.transaction.transactionShipping') }} as transaction_shipping,

    _batch_id,
    _bronze_ingested_at
from unnested
