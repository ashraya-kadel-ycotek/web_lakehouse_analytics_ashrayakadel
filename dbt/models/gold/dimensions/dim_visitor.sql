-- One row per visitor (a browser, not a person), with current values only.
select
    visitor_key,
    full_visitor_id,
    min(session_date) as first_seen_date,
    max(session_date) as last_seen_date,
    arg_min(channel_grouping, (visit_start_at, session_key)) as first_channel,
    count(*) as lifetime_sessions,
    coalesce(bool_or(transactions > 0), false) as is_purchaser
from {{ ref('stg_gold_sessions') }}
group by visitor_key, full_visitor_id
