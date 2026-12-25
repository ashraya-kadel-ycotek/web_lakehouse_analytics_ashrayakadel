-- The reporting date is the Pacific date on which the session started.
select session_key, session_date, visit_start_at
from {{ ref('slv_sessions') }}
where {{ is_selected_date('session_date') }}
    and session_date <> (visit_start_at at time zone 'America/Los_Angeles')::date
