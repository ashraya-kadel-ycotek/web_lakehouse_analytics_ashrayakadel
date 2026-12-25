-- One row per product per hit.
with hits as (
    select
        session_key,
        session_date,
        _batch_id,
        _bronze_ingested_at,
        unnest(hits) as hit
    from {{ ref('stg_ga_sessions') }}
),

products as (
    select
        session_key,
        hit.hitNumber::integer as hit_number,
        session_date,
        _batch_id,
        _bronze_ingested_at,
        -- Both lists have the same length, so they unnest side by side.
        unnest(generate_series(1, len(hit.product)))::integer as product_position,
        unnest(hit.product) as product
    from hits
)

select
    session_key,
    hit_number,
    product_position,
    session_date,

    product.productSKU as product_sku,
    product.v2ProductName as product_name,
    product.v2ProductCategory as product_category,
    product.productBrand as product_brand,
    {{ to_currency('product.productPrice') }} as product_price,
    product.productQuantity as product_quantity,
    coalesce(
        product.productQuantity < 0 or product.productQuantity > 1000,
        false
    ) as is_quantity_outlier,
    {{ to_currency('product.productRevenue') }} as product_revenue,

    -- Google records these flags only as true or NULL.
    coalesce(product.isImpression, false) as is_impression,
    coalesce(product.isClick, false) as is_click,

    _batch_id,
    _bronze_ingested_at
from products
