-- Hits per session equal the session's own hit total, and pageviews (when present)
-- equal its number of PAGE hits.
with hits as (
    select
        session_key,
        count(*) as hit_count,
        count(*) filter (where hit_type = 'PAGE') as page_count
    from {{ ref('slv_hits') }}
    where {{ is_selected_date('session_date') }}
    group by 1
)

select sessions.session_key, sessions.hits, sessions.pageviews, hit_count, page_count
from {{ ref('slv_sessions') }} as sessions
left join hits using (session_key)
where {{ is_selected_date('sessions.session_date') }}
    and (
        sessions.hits is distinct from hit_count
        or (sessions.pageviews is not null and sessions.pageviews is distinct from page_count)
    )
