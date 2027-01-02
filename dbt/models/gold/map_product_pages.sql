{#- The product of each real product page. Google does not name it. Not stored: it is
    part of dim_page, and uses every loaded date like the other dimensions. -#}
{{ config(materialized='ephemeral') }}

with pages as (
    select
        session_key,
        hit_number,
        is_product_page,
        page_title,
        {{ product_page_name('page_path') }} as product_page
    from {{ ref('stg_gold_hits') }}
    where {{ product_page_name('page_path') }} is not null
),

-- First choice: what visitors added to the cart on this page.
added as (
    select pages.product_page, products.product_sku, 1 as choice, count(*) as row_count
    from {{ ref('slv_hit_products') }} as products
    join pages using (session_key, hit_number)
    join {{ ref('slv_hits') }} as hits using (session_key, hit_number)
    where hits.ecommerce_action_type = 3
        and not products.is_impression
        and {{ unknown('products.product_sku') }} <> 'Unknown'
    group by 1, 2
),

-- Second choice: a product with the same name as the title of the page.
names as (
    select
        regexp_replace(lower(trim(product_name)), '\s+', ' ', 'g') as name,
        min(product_sku) as product_sku
    from {{ ref('dim_product') }}
    where product_name <> 'Unknown'
    group by 1
),

titled as (
    select pages.product_page, names.product_sku, 2 as choice, count(*) as row_count
    from pages
    join names
        on names.name = regexp_replace(
            lower(trim(replace(pages.page_title, 'The Google Merchandise Store/', ''))),
            '\s+', ' ', 'g'
        )
    where pages.is_product_page
    group by 1, 2
)

select product_page, product_sku
from (select * from added union all select * from titled)
qualify row_number() over (
    partition by product_page order by choice, row_count desc, product_sku
) = 1
