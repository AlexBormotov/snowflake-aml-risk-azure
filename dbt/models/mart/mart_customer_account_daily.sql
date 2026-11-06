{{ config(grants=reader_grants()) }}

-- One row per customer, account and booking date with the account's debit and credit activity in minor units of
-- the account currency. Amounts come from the current transaction versions, so a backdated correction changes only
-- the row of its own booking date; deleted transactions drop out. The customer's segment and name are those valid
-- on the booking date (pit_customer).

with account_day as (
    select
        debit_account_hk as account_hk,
        booking_date,
        count(*) as debit_count,
        sum(amount_minor) as debit_amount_minor,
        sum({{ key_hash('transaction_id') }}) as debit_key_checksum,
        0 as credit_count,
        0 as credit_amount_minor
    from {{ ref('bv_transaction_current') }}
    group by debit_account_hk, booking_date

    union all

    select
        credit_account_hk as account_hk,
        booking_date,
        0 as debit_count,
        0 as debit_amount_minor,
        0 as debit_key_checksum,
        count(*) as credit_count,
        sum(amount_minor) as credit_amount_minor
    from {{ ref('bv_transaction_current') }}
    group by credit_account_hk, booking_date
),

account_day_totals as (
    select
        account_hk,
        booking_date,
        sum(debit_count) as debit_count,
        sum(debit_amount_minor) as debit_amount_minor,
        sum(debit_key_checksum) as debit_key_checksum,
        sum(credit_count) as credit_count,
        sum(credit_amount_minor) as credit_amount_minor
    from account_day
    group by account_hk, booking_date
)

select
    a.customer_id,
    a.account_id,
    d.booking_date,
    a.currency,
    c.segment,
    c.full_name,
    cast(d.debit_count as bigint) as debit_count,
    cast(d.debit_amount_minor as bigint) as debit_amount_minor,
    cast(d.debit_key_checksum as decimal(38, 0)) as debit_key_checksum,
    cast(d.credit_count as bigint) as credit_count,
    cast(d.credit_amount_minor as bigint) as credit_amount_minor
from account_day_totals as d
inner join {{ ref('bv_account_current') }} as a on a.account_hk = d.account_hk
inner join {{ ref('pit_customer') }} as p
    on p.customer_hk = a.customer_hk and p.as_of_date = cast(d.booking_date as timestamp)
inner join {{ ref('sat_customer_details') }} as c
    on c.customer_hk = p.sat_customer_details_pk and c.load_datetime = p.sat_customer_details_ldts
