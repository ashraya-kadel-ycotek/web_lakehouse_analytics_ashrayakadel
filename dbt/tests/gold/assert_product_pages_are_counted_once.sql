-- Every opened product page is one product view, unless its product is unknown.
-- The pages are found in another way than in the models: by the end of the address.
with opened as (
    select hits.session_key, hits.hit_number, pages.product_sku
    from {{ ref('slv_hits') }} as hits
    left join {{ ref('dim_page') }} as pages
        on {{ unknown('hits.hostname') }} = pages.hostname
        and {{ unknown('hits.page_path') }} = pages.page_path
    where {{ is_selected_date('hits.session_date') }}
        and hits.hit_type = 'PAGE'
        and coalesce(hits.ecommerce_action_type, 0) <> 2
        and contains(lower(split_part(split_part(hits.page_path, '?', 1), '#', 1)), '.axd')
),

counted as (
    select session_key, hit_number, count(*) as row_count, sum(product_views) as product_views
    from {{ ref('fct_product_events') }}
    where product_position = 0 and {{ is_selected_date('session_date') }}
    group by 1, 2
)

select
    coalesce(opened.session_key, counted.session_key) as session_key,
    coalesce(opened.hit_number, counted.hit_number) as hit_number,
    opened.product_sku,
    counted.row_count
from opened
full join counted using (session_key, hit_number)
where (opened.product_sku is distinct from 'Unknown' or counted.row_count is not null)
    and (
        opened.session_key is null
        or opened.product_sku is null
        or opened.product_sku = 'Unknown'
        or counted.row_count is distinct from 1
        or counted.product_views is distinct from 1
    )
