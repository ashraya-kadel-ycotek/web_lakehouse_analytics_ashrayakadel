-- One row per SKU. The SKU changes between viewing and buying, but the name does
-- not, so reports group by product_name.
with products as (
    select
        product_sku,
        session_date,
        hit_number,
        session_key,
        is_impression,
        replace({{ unknown('product_name') }}, '&quot;', '"') as product_name,
        {{ unknown('product_brand') }} as product_brand,
        {{ unknown('product_category') }} as product_category
    from {{ ref('slv_hit_products') }}
),

products_sold as (
    select products.product_sku, products.product_quantity
    from {{ ref('slv_hit_products') }} as products
    join {{ ref('slv_hits') }} as hits using (session_key, hit_number)
    where hits.ecommerce_action_type = 6 and products.product_revenue is not null
),

latest as (
    select product_sku, product_name, product_brand
    from products
    group by product_sku, product_name, product_brand, session_date
    qualify row_number() over (
        partition by product_sku
        order by session_date desc, count(*) desc, product_name, product_brand
    ) = 1
),

-- Google records the page a product was shown on, not its category.
category_rows as (
    select
        latest.product_name,
        products.product_category,
        hits.ecommerce_action_type <> 6 as is_opened,
        -- A brand is not a type of product: "Home/Shop by Brand/YouTube/" or "YouTube".
        regexp_matches(
            rtrim(products.product_category, '/'),
            '(Shop by Brand|Google|Android|YouTube|Waze)$'
        ) as is_brand,
        count(*) as row_count
    from products
    join latest using (product_sku)
    join {{ ref('slv_hits') }} as hits using (session_key, hit_number)
    -- List click, detail view, add to cart, and purchase.
    where hits.ecommerce_action_type in (1, 2, 3, 6)
        and not products.is_impression
        and products.product_category <> 'Unknown'
        and latest.product_name <> 'Unknown'
    group by 1, 2, 3, 4
),

-- First choice: the category each name was most often clicked, viewed or added to
-- cart from.
opened as (
    select product_name, product_category
    from category_rows
    where is_opened and not is_brand
    qualify row_number() over (
        partition by product_name order by row_count desc, product_category
    ) = 1
),

-- Backup: the short label on the sale, such as "Apparel".
sold as (
    select product_name, product_category
    from category_rows
    where not is_opened and not is_brand
    qualify row_number() over (
        partition by product_name order by row_count desc, product_category
    ) = 1
),

-- Last choice: a brand page.
brands as (
    select product_name, product_category
    from category_rows
    where is_brand
    qualify row_number() over (
        partition by product_name
        order by is_opened desc, row_count desc, product_category
    ) = 1
),

-- The full category that ends with a label: "Apparel" is "Home/Apparel/".
full_categories as (
    select
        split_part(rtrim(product_category, '/'), '/', -1) as label,
        product_category
    from category_rows
    where is_opened and not is_brand
    group by product_category
    qualify row_number() over (
        partition by split_part(rtrim(product_category, '/'), '/', -1)
        order by sum(row_count) desc, product_category
    ) = 1
),

-- Every sale of a name, on all loaded dates. So a product that did not sell in one
-- month can be told from a product that never sold.
sales as (
    select latest.product_name, sum(products.product_quantity)::bigint as units
    from products_sold as products
    join latest using (product_sku)
    group by 1
),

products_with_category as (
    select
        {{ surrogate_key(['latest.product_sku']) }} as product_key,
        latest.product_sku,
        latest.product_name,
        coalesce(
            opened.product_category,
            full_categories.product_category,
            sold.product_category,
            brands.product_category,
            'Unknown'
        ) as product_category,
        latest.product_brand,
        coalesce(sales.units, 0) as lifetime_units_sold
    from latest
    left join opened using (product_name)
    left join sold on latest.product_name = sold.product_name
    left join brands on latest.product_name = brands.product_name
    left join full_categories on sold.product_category = full_categories.label
    left join sales on latest.product_name = sales.product_name
)

select
    *,
    -- The last part of the path: "Home/Apparel/Men's/" becomes "Men's".
    split_part(rtrim(product_category, '/'), '/', -1) as category_short
from products_with_category
