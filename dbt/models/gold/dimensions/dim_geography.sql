-- One row per place.
select geography_key, continent, sub_continent, country, region, metro, city
from {{ ref('stg_gold_sessions') }}
group by geography_key, continent, sub_continent, country, region, metro, city
-- Keep the latest continent if Google ever recorded two.
qualify row_number() over (
    partition by geography_key
    order by max(session_date) desc, count(*) desc, continent, sub_continent
) = 1
