-- A week starts on Monday, has one label and one note, and is complete only with 7
-- loaded days. It is compared only when the week before is complete too.
-- The days are counted from the fact, while dim_date counts them from Silver.
with weeks as (
    select
        week_start,
        max(date_key) as last_day,
        count(distinct week_label) as labels,
        count(distinct week_note) as notes,
        min(week_note) as week_note,
        bool_and(is_complete_week) as all_complete,
        bool_or(is_complete_week) as any_complete,
        count(session_date) = 7 as has_7_days
    from {{ ref('dim_date') }}
    left join (select distinct session_date from {{ ref('fct_sessions') }})
        on date_key = session_date
    group by week_start
)

select week_start
from weeks
qualify
    isodow(week_start) != 1
    or last_day > week_start + 6
    or labels != 1
    or notes != 1
    or all_complete != has_7_days
    or any_complete != has_7_days
    or starts_with(week_note, 'Compared')
        != (has_7_days and coalesce(lag(has_7_days) over (order by week_start), false))
