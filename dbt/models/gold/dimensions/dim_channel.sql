-- One row per combination of channel details.
select distinct
    channel_key,
    channel_grouping,
    traffic_source,
    traffic_medium,
    campaign,
    keyword,
    ad_content,
    -- Google's own advertising channels.
    channel_grouping in ('Paid Search', 'Display', 'Other Advertising') as is_paid
from {{ ref('stg_gold_sessions') }}
