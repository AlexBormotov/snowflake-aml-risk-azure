-- Business vault: every account with its owner and current attributes.
with ranked as (
    select
        s.account_hk,
        s.currency,
        row_number() over (partition by s.account_hk order by s.load_datetime desc) as version_rank
    from {{ ref('sat_account_details') }} as s
)

select
    ha.account_hk,
    ha.account_id,
    ca.customer_hk,
    hc.customer_id,
    r.currency
from ranked as r
inner join {{ ref('hub_account') }} as ha on ha.account_hk = r.account_hk
inner join {{ ref('link_customer_account') }} as ca on ca.account_hk = r.account_hk
inner join {{ ref('hub_customer') }} as hc on hc.customer_hk = ca.customer_hk
where r.version_rank = 1
