-- Every hit has a session, and every product has a hit.
select 'hit without session' as problem, hits.session_key, hits.hit_number
from {{ ref('slv_hits') }} as hits
anti join {{ ref('slv_sessions') }} as sessions
    on hits.session_key = sessions.session_key
where {{ is_selected_date('hits.session_date') }}

union all

select 'product without hit', products.session_key, products.hit_number
from {{ ref('slv_hit_products') }} as products
anti join {{ ref('slv_hits') }} as hits
    on products.session_key = hits.session_key
    and products.hit_number = hits.hit_number
where {{ is_selected_date('products.session_date') }}
