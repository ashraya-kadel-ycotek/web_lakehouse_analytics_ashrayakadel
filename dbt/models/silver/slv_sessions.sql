-- One row per session per date.
select
    session_key,
    fullVisitorId as full_visitor_id,
    visitId as visit_id,
    session_date,
    visitNumber::integer as visit_number,
    to_timestamp(visitStartTime) as visit_start_at,

    channelGrouping as channel_grouping,
    trafficSource.source as traffic_source,
    trafficSource.medium as traffic_medium,
    trafficSource.campaign as campaign,
    trafficSource.keyword as keyword,
    trafficSource.adContent as ad_content,
    trafficSource.referralPath as referral_path,
    -- Google records this flag only as true or NULL.
    coalesce(trafficSource.isTrueDirect, false) as is_true_direct,
    -- A site on the domain of Google's headquarters. Google names only the channel
    -- (Referral), so the page before the visit is the only sign of it.
    len(list_filter(
        hits, lambda hit: hit.referer like 'https://mall.googleplex.com%'
    )) > 0 as came_from_google_site,

    device.deviceCategory as device_category,
    device.browser as browser,
    device.operatingSystem as operating_system,
    device.isMobile as is_mobile,

    geoNetwork.continent as continent,
    geoNetwork.subContinent as sub_continent,
    geoNetwork.country as country,
    geoNetwork.region as region,
    geoNetwork.metro as metro,
    geoNetwork.city as city,

    totals.visits::integer as visits,
    totals.hits::integer as hits,
    totals.pageviews::integer as pageviews,
    totals.timeOnSite::integer as time_on_site_seconds,
    totals.bounces::integer as bounces,
    coalesce(totals.bounces = 1, false) as is_bounce,
    totals.newVisits::integer as new_visits,
    totals.sessionQualityDim::integer as session_quality,
    totals.transactions::integer as transactions,
    {{ to_currency('totals.transactionRevenue') }} as transaction_revenue,
    {{ to_currency('totals.totalTransactionRevenue') }} as total_transaction_revenue,

    _batch_id,
    _bronze_ingested_at
from {{ ref('stg_ga_sessions') }}
