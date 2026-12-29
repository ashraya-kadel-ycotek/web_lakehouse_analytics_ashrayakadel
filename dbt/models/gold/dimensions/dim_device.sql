-- One row per device type, browser and operating system.
select device_key, device_category, browser, operating_system, is_mobile
from {{ ref('stg_gold_sessions') }}
group by device_key, device_category, browser, operating_system, is_mobile
-- Keep the latest flag if Google ever recorded both.
qualify row_number() over (
    partition by device_key
    order by max(session_date) desc, count(*) desc, is_mobile
) = 1
