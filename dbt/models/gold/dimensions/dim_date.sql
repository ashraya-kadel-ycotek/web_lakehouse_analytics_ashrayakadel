-- One row per day. Full years, because Power BI requires them in a date table.
select
    day::date as date_key,
    day(day) as day,
    weekofyear(day) as iso_week,
    month(day) as month,
    quarter(day) as quarter,
    year(day) as year,
    strftime(day, '%Y-%m (%B)') as month_label,
    isodow(day) >= 6 as is_weekend
from generate_series(date '2016-01-01', date '2017-12-31', interval 1 day) as days(day)
