-- One row per hit.
select
    hits.session_key,
    hits.hit_number,
    hits.session_date,
    sessions.visitor_key,
    sessions.channel_key,
    sessions.device_key,
    sessions.geography_key,
    hits.page_key,
    hits.ecommerce_action_type as action_type,
    (hits.hit_type = 'PAGE')::integer as page_views,
    (hits.hit_type = 'EVENT')::integer as events
from {{ ref('stg_gold_hits') }} as hits
join {{ ref('fct_sessions') }} as sessions using (session_key)
where {{ is_selected_date('hits.session_date') }}
