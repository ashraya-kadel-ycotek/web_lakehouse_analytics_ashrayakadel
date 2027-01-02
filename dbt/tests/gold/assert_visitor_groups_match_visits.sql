-- A visitor is in the group "Google site" exactly when one of the visits came from there.
with visits as (
    select distinct full_visitor_id
    from {{ ref('slv_sessions') }}
    where came_from_google_site
)

select visitors.full_visitor_id, visitors.visitor_group
from {{ ref('dim_visitor') }} as visitors
left join visits using (full_visitor_id)
where visitors.visitor_group is distinct from
    case when visits.full_visitor_id is null then 'Other' else 'Google site' end
