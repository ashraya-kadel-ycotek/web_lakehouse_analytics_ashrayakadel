-- A day with checkouts but no order. Google's tracking was probably down, as on
-- 3 August 2016.
{{ config(severity='warn') }}

select session_date, count(*) filter (where has_checkout) as checkout_sessions
from {{ ref('fct_sessions') }}
where {{ is_selected_date('session_date') }}
group by session_date
having count(*) filter (where has_checkout) > 0
    and count(*) filter (where has_purchase) = 0
