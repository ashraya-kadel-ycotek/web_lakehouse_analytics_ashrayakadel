-- The visits from mall.googleplex.com equal Bronze for each date, counted another way:
-- from the host of every single hit.
with hits as (
    select
        _source_date as session_date,
        fullVisitorId,
        visitId,
        unnest(hits) as hit
    from {{ source('ga_raw', 'ga_sessions') }}
    where {{ is_selected_date('_source_date') }}
),

bronze as (
    select session_date, count(distinct (fullVisitorId, visitId)) as visits
    from hits
    where split_part(hit.referer, '/', 3) = 'mall.googleplex.com'
    group by 1
),

silver as (
    select session_date, count(*) as visits
    from {{ ref('slv_sessions') }}
    where came_from_google_site and {{ is_selected_date('session_date') }}
    group by 1
)

select 'missing or different in Silver' as problem, *
from (select * from bronze except select * from silver)
union all
select 'missing or different in Bronze', *
from (select * from silver except select * from bronze)
