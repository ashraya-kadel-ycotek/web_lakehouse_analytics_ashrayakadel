{#- The only model that reads Bronze. It is not stored: dbt inserts it into the
    models below. Columns are listed by name so new Bronze fields change nothing. -#}
{{ config(materialized='ephemeral') }}

select
    -- concat_ws skips NULLs, so the tests require all three fields to be present.
    md5(concat_ws('|', fullVisitorId, visitId::varchar, date)) as session_key,
    fullVisitorId,
    visitId,
    strptime(date, '%Y%m%d')::date as session_date,
    visitNumber,
    visitStartTime,
    channelGrouping,
    trafficSource,
    device,
    geoNetwork,
    totals,
    hits,
    _batch_id,
    _ingested_at as _bronze_ingested_at
from {{ source('ga_raw', 'ga_sessions') }}
where {{ is_selected_date('_source_date') }}
