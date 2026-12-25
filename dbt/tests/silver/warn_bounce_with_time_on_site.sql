-- A bounced session should have no time on site. Known to happen rarely.
{{ config(severity='warn') }}

select session_key, bounces, time_on_site_seconds
from {{ ref('slv_sessions') }}
where {{ is_selected_date('session_date') }}
    and is_bounce
    and time_on_site_seconds is not null
