-- At most 2% of the opened product pages have no known product. More would mean that
-- the website changed its addresses. It looks at all dates, because one small day
-- says little.
select
    count(*) as opened,
    count(*) filter (where pages.product_sku = 'Unknown') as unknown_product
from {{ ref('fct_hits') }} as hits
join {{ ref('dim_page') }} as pages using (page_key)
where hits.page_views = 1
    and hits.action_type <> 2
    and {{ product_page_name('pages.page_path') }} is not null
having count(*) filter (where pages.product_sku = 'Unknown') > 0.02 * count(*)
