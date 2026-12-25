-- Money totals equal the Bronze totals (in millionths), for each date.
with bronze as (
    select
        _source_date as session_date,
        sum(totals.transactionRevenue)::hugeint as session_revenue,
        sum(totals.totalTransactionRevenue)::hugeint as session_total_revenue,
        sum(list_sum(list_transform(hits, lambda hit: hit.transaction.transactionRevenue)))::hugeint as hit_revenue,
        sum(list_sum(list_transform(hits, lambda hit: hit.transaction.transactionTax)))::hugeint as hit_tax,
        sum(list_sum(list_transform(hits, lambda hit: hit.transaction.transactionShipping)))::hugeint as hit_shipping,
        sum(list_sum(list_transform(hits, lambda hit:
            list_sum(list_transform(hit.product, lambda item: item.productRevenue)))))::hugeint as product_revenue,
        sum(list_sum(list_transform(hits, lambda hit:
            list_sum(list_transform(hit.product, lambda item: item.productPrice)))))::hugeint as product_price
    from {{ source('ga_raw', 'ga_sessions') }}
    where {{ is_selected_date('_source_date') }}
    group by 1
),

sessions as (
    select
        session_date,
        (sum(transaction_revenue) * 1000000)::hugeint as session_revenue,
        (sum(total_transaction_revenue) * 1000000)::hugeint as session_total_revenue
    from {{ ref('slv_sessions') }} group by 1
),

hits as (
    select
        session_date,
        (sum(transaction_revenue) * 1000000)::hugeint as hit_revenue,
        (sum(transaction_tax) * 1000000)::hugeint as hit_tax,
        (sum(transaction_shipping) * 1000000)::hugeint as hit_shipping
    from {{ ref('slv_hits') }} group by 1
),

products as (
    select
        session_date,
        (sum(product_revenue) * 1000000)::hugeint as product_revenue,
        (sum(product_price) * 1000000)::hugeint as product_price
    from {{ ref('slv_hit_products') }} group by 1
)

-- EXCEPT treats two NULLs as equal, so a missing total must be missing in both.
select * from bronze
except
select * from sessions join hits using (session_date) join products using (session_date)
