-- Revenue needs a sale: a session with revenue has a transaction, and a product
-- that was only shown in a list has no revenue. The opposite case, a transaction
-- without revenue, is a known quirk (see warn_revenue_quirks).
select 'session revenue without transaction' as problem, session_key, null as hit_number
from {{ ref('slv_sessions') }}
where {{ is_selected_date('session_date') }}
    and transactions is null
    and (transaction_revenue is not null or total_transaction_revenue is not null)

union all

select 'impression with revenue', session_key, hit_number
from {{ ref('slv_hit_products') }}
where {{ is_selected_date('session_date') }}
    and is_impression
    and product_revenue is not null
