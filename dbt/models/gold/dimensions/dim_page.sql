-- One row per page, with its latest title, plus one Unknown page for sessions
-- without a landing page. Only real product pages have a product.
with pages as (
    select page_key, hostname, page_path, page_title, page_path_level_1, session_date
    from {{ ref('stg_gold_hits') }}

    union all

    select
        {{ surrogate_key(["'Unknown'", "'Unknown'"]) }},
        'Unknown', 'Unknown', 'Unknown', 'Unknown', null
),

latest as (
    select page_key, hostname, page_path, page_title, page_path_level_1
    from pages
    group by page_key, hostname, page_path, page_title, page_path_level_1, session_date
    qualify row_number() over (
        partition by page_key
        order by session_date desc nulls last, count(*) desc, page_title, page_path_level_1
    ) = 1
)

select latest.*, coalesce(product_pages.product_sku, 'Unknown') as product_sku
from latest
left join {{ ref('map_product_pages') }} as product_pages
    on {{ product_page_name('latest.page_path') }} = product_pages.product_page
