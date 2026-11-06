-- Business vault: the current, live version of every transaction with its debit and credit accounts.
-- Materialised so downstream joins see real row counts instead of a planner guess on a window filter.
with ranked as (
    select
        s.transaction_hk,
        s.amount_minor,
        s.currency,
        s.booking_date,
        s._is_deleted,
        row_number() over (partition by s.transaction_hk order by s.load_datetime desc) as version_rank
    from {{ ref('sat_transaction_details') }} as s
)

select
    h.transaction_hk,
    h.transaction_id,
    l.debit_account_hk,
    l.credit_account_hk,
    r.amount_minor,
    r.currency,
    r.booking_date
from ranked as r
inner join {{ ref('hub_transaction') }} as h on h.transaction_hk = r.transaction_hk
inner join {{ ref('link_account_transaction') }} as l on l.transaction_hk = r.transaction_hk
where r.version_rank = 1 and not r._is_deleted
