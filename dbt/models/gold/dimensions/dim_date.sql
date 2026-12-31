-- One row per day. Full years, because Power BI requires them in a date table.
with days as (
    select
        day::date as date_key,
        date_trunc('week', day)::date as week_start
    from generate_series(date '2016-01-01', date '2017-12-31', interval 1 day) as days(day)
),

loaded_days as (
    select distinct session_date from {{ ref('stg_gold_sessions') }}
),

weeks as (
    select
        week_start,
        strftime(week_start, '%Y-%m-%d') || ' to ' || strftime(week_start + 6, '%Y-%m-%d')
            as week_dates,
        count(session_date) as loaded,
        lag(week_dates) over (order by week_start) as dates_before,
        lag(loaded) over (order by week_start) as loaded_before
    from days
    left join loaded_days on date_key = session_date
    group by week_start
)

select
    date_key,
    day(date_key) as day,
    weekofyear(date_key) as iso_week,
    month(date_key) as month,
    quarter(date_key) as quarter,
    year(date_key) as year,
    strftime(date_key, '%Y-%m (%B)') as month_label,
    isodow(date_key) >= 6 as is_weekend,
    week_start,
    week_dates || if(loaded = 7, '', ' (incomplete)') as week_label,
    loaded = 7 as is_complete_week,
    -- Power BI shows this text and the AI repeats it, so both say the same.
    case
        when loaded = 0 then 'No data for this week.'
        when loaded < 7 then 'This week is incomplete: only ' || loaded
            || ' of 7 days have data. It is not compared with the week before.'
        when loaded_before = 7 then 'Compared with the week before, ' || dates_before || '.'
        else 'No comparison: the week before, ' || dates_before || ', is incomplete. Only '
            || loaded_before || ' of 7 days have data.'
    end as week_note
from days
join weeks using (week_start)
