-- The same order ID and amount twice in one session may be a reloaded order page.
{{ config(severity='warn') }}

select session_key, transaction_id, transaction_revenue, count(*) as order_count
from {{ ref('fct_transactions') }}
where {{ is_selected_date('session_date') }}
group by session_key, transaction_id, transaction_revenue
having count(*) > 1
