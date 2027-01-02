# The BigQuery SQL of the validation

Each query reads Google's raw tables, not our lakehouse. It was written separately from the SQL of the AI, so the same answer means that the whole way from BigQuery to the answer is right.

- **To run one:** paste it into the [BigQuery console](https://console.cloud.google.com/bigquery). The data is public. The biggest queries read about 500 MB.
- **Revenue** is the value of the goods, without tax and shipping.
- The results are in [validation.md](validation.md). Questions 25, 26 and 28 to 30 have no SQL: they ask for something unclear, something we have no data for, or a change of the data.

## 1. How many sessions were there in February 2017?

```sql
select
  countif(totals.visits = 1) as sessions
from `bigquery-public-data.google_analytics_sample.ga_sessions_201702*`
```

## 2. How many users were there in January 2017?

A user is a browser, not a person.

```sql
select
  count(distinct fullVisitorId) as users
from `bigquery-public-data.google_analytics_sample.ga_sessions_201701*`
```

## 3. What was the revenue in February 2017?

Google stores money multiplied by one million.

```sql
select
  round(sum(totals.totalTransactionRevenue) / 1e6, 2) as revenue
from `bigquery-public-data.google_analytics_sample.ga_sessions_201702*`
```

## 4. And in January?

```sql
select
  round(sum(totals.totalTransactionRevenue) / 1e6, 2) as revenue
from `bigquery-public-data.google_analytics_sample.ga_sessions_201701*`
```

## 5. What was the conversion rate in December 2016?

Share of visits with at least one order.

```sql
select
  round(100 * countif(totals.transactions >= 1) / countif(totals.visits = 1), 2) as conversion_rate
from `bigquery-public-data.google_analytics_sample.ga_sessions_201612*`
```

## 6. What was the bounce rate in November 2016?

```sql
select
  round(100 * sum(totals.bounces) / countif(totals.visits = 1), 2) as bounce_rate
from `bigquery-public-data.google_analytics_sample.ga_sessions_201611*`
```

## 7. How did the revenue in February 2017 compare with January?

```sql
with months as (
  select
    left(date, 6) as month,
    sum(totals.totalTransactionRevenue) / 1e6 as revenue
  from `bigquery-public-data.google_analytics_sample.ga_sessions_*`
  where _table_suffix between '20170101' and '20170231'
  group by month
)

select
  round(this.revenue, 2) as revenue,
  round(before.revenue, 2) as revenue_before,
  round(100 * (this.revenue / before.revenue - 1), 1) as change_percent
from months as this, months as before
where this.month = '201702' and before.month = '201701'
```

## 8. How did the sessions in December 2016 compare with November?

```sql
with months as (
  select
    left(date, 6) as month,
    countif(totals.visits = 1) as sessions
  from `bigquery-public-data.google_analytics_sample.ga_sessions_*`
  where _table_suffix between '20161101' and '20161231'
  group by month
)

select
  round(this.sessions, 2) as sessions,
  round(before.sessions, 2) as sessions_before,
  round(100 * (this.sessions / before.sessions - 1), 1) as change_percent
from months as this, months as before
where this.month = '201612' and before.month = '201611'
```

## 9. How did the average order value in January 2017 compare with December?

Revenue divided by the number of orders.

```sql
with months as (
  select
    left(date, 6) as month,
    sum(totals.totalTransactionRevenue) / 1e6 / sum(totals.transactions) as order_value
  from `bigquery-public-data.google_analytics_sample.ga_sessions_*`
  where _table_suffix between '20161201' and '20170131'
  group by month
)

select
  round(this.order_value, 2) as order_value,
  round(before.order_value, 2) as order_value_before,
  round(100 * (this.order_value / before.order_value - 1), 1) as change_percent
from months as this, months as before
where this.month = '201701' and before.month = '201612'
```

## 10. How did the revenue in the week of 20 February 2017 compare with the week before?

Weeks run from Monday to Sunday.

```sql
with weeks as (
  select
    date >= '20170220' as is_this_week,
    sum(totals.totalTransactionRevenue) / 1e6 as revenue
  from `bigquery-public-data.google_analytics_sample.ga_sessions_*`
  where _table_suffix between '20170213' and '20170226'
  group by is_this_week
)

select
  round(this.revenue, 2) as revenue,
  round(before.revenue, 2) as revenue_before,
  round(100 * (this.revenue / before.revenue - 1), 1) as change_percent
from weeks as this, weeks as before
where this.is_this_week and not before.is_this_week
```

## 11. How did the week of 27 February 2017 compare with the week before?

We loaded the data until 28 February, so this week has only 2 of 7 days. The right answer gives no comparison. Google's public data goes on after that day, so the query stops there too.

```sql
select
  count(distinct date) as days_with_data,
  round(sum(totals.totalTransactionRevenue) / 1e6, 2) as revenue
from `bigquery-public-data.google_analytics_sample.ga_sessions_*`
where _table_suffix between '20170227' and '20170228'
```

## 12. Which channel brought the most revenue in February 2017?

```sql
select
  channelGrouping as channel,
  round(sum(totals.totalTransactionRevenue) / 1e6, 2) as revenue
from `bigquery-public-data.google_analytics_sample.ga_sessions_201702*`
group by channel
order by revenue desc
limit 3
```

## 13. How many orders did that channel have?

```sql
select
  channelGrouping as channel,
  sum(totals.transactions) as orders
from `bigquery-public-data.google_analytics_sample.ga_sessions_201702*`
group by channel
order by sum(totals.totalTransactionRevenue) desc
limit 1
```

## 14. What was the conversion rate by device in February 2017?

```sql
select
  device.deviceCategory as device,
  round(100 * countif(totals.transactions >= 1) / countif(totals.visits = 1), 2) as conversion_rate
from `bigquery-public-data.google_analytics_sample.ga_sessions_201702*`
group by device
order by conversion_rate desc
```

## 15. Only for the United States?

```sql
select
  device.deviceCategory as device,
  round(100 * countif(totals.transactions >= 1) / countif(totals.visits = 1), 2) as conversion_rate
from `bigquery-public-data.google_analytics_sample.ga_sessions_201702*`
where geoNetwork.country = 'United States'
group by device
order by conversion_rate desc
```

## 16. Which three countries had the most sessions in February 2017?

```sql
select
  geoNetwork.country as country,
  countif(totals.visits = 1) as sessions
from `bigquery-public-data.google_analytics_sample.ga_sessions_201702*`
group by country
order by sessions desc
limit 3
```

## 17. What was the bounce rate in the shop in February 2017?

Only visits that start in the shop, not on the separate front page.

```sql
select
  round(100 * sum(totals.bounces) / countif(totals.visits = 1), 2) as shop_bounce_rate
from `bigquery-public-data.google_analytics_sample.ga_sessions_201702*`
where exists(
  select 1 from unnest(hits) as hit
  where hit.isEntrance and starts_with(hit.page.hostname, 'shop')
)
```

## 18. Which campaign earned the most in February 2017?

```sql
select
  trafficSource.campaign as campaign,
  round(sum(totals.totalTransactionRevenue) / 1e6, 2) as revenue
from `bigquery-public-data.google_analytics_sample.ga_sessions_201702*`
where trafficSource.campaign != '(not set)'
group by campaign
order by revenue desc
limit 1
```

## 19. How many visits reached each step to an order in February 2017?

Google marks only quick views as product views (action 2). Real product pages end in `.axd`, so we count them too.

```sql
select
  countif(exists(
    select 1 from unnest(hits) as hit
    where hit.eCommerceAction.action_type = '2'
      or (hit.type = 'PAGE' and regexp_contains(lower(hit.page.pagePath), r'^[^?#]*[.]axd'))
  )) as product_view,
  countif(exists(select 1 from unnest(hits) as hit where hit.eCommerceAction.action_type = '3')) as cart,
  countif(exists(select 1 from unnest(hits) as hit where hit.eCommerceAction.action_type = '5')) as checkout,
  countif(totals.transactions >= 1) as purchase
from `bigquery-public-data.google_analytics_sample.ga_sessions_201702*`
```

## 20. What was the cart abandonment in February 2017?

Visits with something in the cart that did not buy in the same visit.

```sql
select
  round(100 * countif(totals.transactions is null) / count(*), 2) as cart_abandonment
from `bigquery-public-data.google_analytics_sample.ga_sessions_201702*`
where exists(select 1 from unnest(hits) as hit where hit.eCommerceAction.action_type = '3')
```

## 21. What share of Referral visits went from checkout to purchase in February 2017?

```sql
select
  round(100 * countif(totals.transactions >= 1) / countif(
    exists(select 1 from unnest(hits) as hit where hit.eCommerceAction.action_type = '5')
  ), 2) as checkout_to_purchase
from `bigquery-public-data.google_analytics_sample.ga_sessions_201702*`
where channelGrouping = 'Referral'
```

## 22. Which three product categories earned the most in February 2017?

Google writes only a short label such as "Apparel" on a sale. So each product gets the category that visitors opened it from most often.

```sql
with names as (  -- the latest name of each product number (SKU)
  select product.productSKU as sku, replace(product.v2ProductName, '&quot;', '"') as name
  from `bigquery-public-data.google_analytics_sample.ga_sessions_*`, unnest(hits) as hit, unnest(hit.product) as product
  where _table_suffix between '20161101' and '20170228'
  group by sku, name, product.productBrand, date
  qualify row_number() over (partition by sku order by date desc, count(*) desc, name) = 1
),

categories as (  -- the category each product was opened from most often
  select name, array_reverse(split(rtrim(product.v2ProductCategory, '/'), '/'))[offset(0)] as category
  from `bigquery-public-data.google_analytics_sample.ga_sessions_*`, unnest(hits) as hit, unnest(hit.product) as product
  join names on names.sku = product.productSKU
  where _table_suffix between '20161101' and '20170228'
    and hit.eCommerceAction.action_type in ('1', '2', '3')
    and product.isImpression is null
    and product.v2ProductCategory not in ('', '(not set)')
    and not contains_substr(product.v2ProductCategory, '${')
    and not regexp_contains(rtrim(product.v2ProductCategory, '/'), r'(Shop by Brand|Google|Android|YouTube|Waze)$')
  group by name, product.v2ProductCategory
  qualify row_number() over (partition by name order by count(*) desc, product.v2ProductCategory) = 1
)

select category, round(sum(product.productRevenue) / 1e6, 2) as revenue
from `bigquery-public-data.google_analytics_sample.ga_sessions_201702*`, unnest(hits) as hit, unnest(hit.product) as product
join names on names.sku = product.productSKU
join categories using (name)
where hit.eCommerceAction.action_type = '6' and product.productRevenue is not null
group by category
order by revenue desc
limit 3
```

## 23. Which products sold best in Notebooks & Journals in February 2017?

```sql
with names as (  -- the latest name of each product number (SKU)
  select product.productSKU as sku, replace(product.v2ProductName, '&quot;', '"') as name
  from `bigquery-public-data.google_analytics_sample.ga_sessions_*`, unnest(hits) as hit, unnest(hit.product) as product
  where _table_suffix between '20161101' and '20170228'
  group by sku, name, product.productBrand, date
  qualify row_number() over (partition by sku order by date desc, count(*) desc, name) = 1
),

categories as (  -- the category each product was opened from most often
  select name, array_reverse(split(rtrim(product.v2ProductCategory, '/'), '/'))[offset(0)] as category
  from `bigquery-public-data.google_analytics_sample.ga_sessions_*`, unnest(hits) as hit, unnest(hit.product) as product
  join names on names.sku = product.productSKU
  where _table_suffix between '20161101' and '20170228'
    and hit.eCommerceAction.action_type in ('1', '2', '3')
    and product.isImpression is null
    and product.v2ProductCategory not in ('', '(not set)')
    and not contains_substr(product.v2ProductCategory, '${')
    and not regexp_contains(rtrim(product.v2ProductCategory, '/'), r'(Shop by Brand|Google|Android|YouTube|Waze)$')
  group by name, product.v2ProductCategory
  qualify row_number() over (partition by name order by count(*) desc, product.v2ProductCategory) = 1
)

select name, round(sum(product.productRevenue) / 1e6, 2) as revenue
from `bigquery-public-data.google_analytics_sample.ga_sessions_201702*`, unnest(hits) as hit, unnest(hit.product) as product
join names on names.sku = product.productSKU
join categories using (name)
where hit.eCommerceAction.action_type = '6' and product.productRevenue is not null
  and category = 'Notebooks & Journals'
group by name
order by revenue desc
limit 3
```

## 24. Which products were viewed but not bought in February 2017?

Only products with 50 views or more, as in the report. Ten products that were sold under a similar name are left out.

```sql
with names as (  -- the latest name of each product number (SKU)
  select product.productSKU as sku, replace(product.v2ProductName, '&quot;', '"') as name
  from `bigquery-public-data.google_analytics_sample.ga_sessions_*`, unnest(hits) as hit, unnest(hit.product) as product
  where _table_suffix between '20161101' and '20170228'
  group by sku, name, product.productBrand, date
  qualify row_number() over (partition by sku order by date desc, count(*) desc, name) = 1
),

page_hits as (  -- real product pages, which Google does not name
  select
    date, hit.type, hit.eCommerceAction.action_type as action, hit.product,
    lower(regexp_extract(hit.page.pagePath, r'^[^?#]*?([^/?#;]+[.][aA][xX][dD])')) as page,
    regexp_replace(lower(trim(replace(hit.page.pageTitle, 'The Google Merchandise Store/', ''))), r'\s+', ' ') as title
  from `bigquery-public-data.google_analytics_sample.ga_sessions_*`, unnest(hits) as hit
  where _table_suffix between '20161101' and '20170228'
),

page_products as (  -- what visitors put in the cart there, or else the title of the page
  select page, sku
  from (
    select page, product.productSKU as sku, 1 as choice, count(*) as found
    from page_hits, unnest(product) as product
    where page is not null and action = '3' and product.isImpression is null
    group by page, sku
    union all
    select page, titles.sku, 2, count(*)
    from page_hits
    join (
      select regexp_replace(lower(trim(name)), r'\s+', ' ') as title, min(sku) as sku
      from names group by title
    ) as titles using (title)
    where page is not null and type = 'PAGE' and action != '2'
    group by page, sku
  )
  qualify row_number() over (partition by page order by choice, found desc, sku) = 1
),

events as (
  select
    product.productSKU as sku,
    if(hit.eCommerceAction.action_type = '2' and hit.type = 'PAGE' and product.isImpression is null, 1, 0) as views,
    if(hit.eCommerceAction.action_type = '3' and product.isImpression is null, 1, 0) as carts,
    if(hit.eCommerceAction.action_type = '6' and product.productRevenue is not null, product.productQuantity, 0) as sold
  from `bigquery-public-data.google_analytics_sample.ga_sessions_201702*`, unnest(hits) as hit, unnest(hit.product) as product
  union all
  select sku, 1, 0, 0
  from page_hits
  join page_products using (page)
  where date >= '20170201' and type = 'PAGE' and action != '2'
)

select name, sum(events.views) as views, sum(events.carts) as carts
from events
join names using (sku)
where name not in (  -- sold under a similar name
  "Google Men's Weatherblock Shell Jacket Black", "Google Women's Weatherblock Shell Jacket Black",
  "Google Women's Performance Full Zip Jacket Black", "Google Men's Softshell Jacket Black/Grey",
  "Google Collapsible Duffel", "Google Stretch Fit Hat", "Yoga Mat",
  "Google Women's 3/4 Sleeve Baseball Raglan Heather/Black", "Google Leather Journal", "Android Stretch Fit Hat"
)
group by name
having sum(events.sold) = 0 and sum(events.views) >= 50
order by carts desc, views desc
```

## 27. Is Referral our best channel?

February 2017. Many Referral visitors come from a site of Google itself.

```sql
with google_visitors as (  -- came from Google's own site at least once
  select distinct fullVisitorId
  from `bigquery-public-data.google_analytics_sample.ga_sessions_*`, unnest(hits) as hit
  where _table_suffix between '20161101' and '20170228'
    and starts_with(hit.referer, 'https://mall.googleplex.com')
)

select
  round(100 * countif(totals.transactions >= 1) / countif(totals.visits = 1), 2) as conversion_rate,
  round(100 * countif(totals.transactions >= 1 and google_visitors.fullVisitorId is null)
    / countif(totals.visits = 1 and google_visitors.fullVisitorId is null), 2) as without_google_site
from `bigquery-public-data.google_analytics_sample.ga_sessions_201702*`
left join google_visitors using (fullVisitorId)
where channelGrouping = 'Referral'
```
