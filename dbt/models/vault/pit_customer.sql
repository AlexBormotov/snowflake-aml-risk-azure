{{ config(materialized='table') }}

-- Point-in-time table: for each customer and as-of date, the key and load timestamp of the satellite version
-- valid on that date. Hand-written because automate_dv 0.11 deprecates its pit() macro as not fit for purpose.
-- Each version is valid from its load timestamp until the next version's; dates before a customer's first load
-- get no row, so marts never invent a version.
with versions as (
    select
        customer_hk,
        load_datetime,
        lead(load_datetime) over (partition by customer_hk order by load_datetime) as next_load_datetime
    from {{ ref('sat_customer_details') }}
)

select
    v.customer_hk,
    d.as_of_date,
    v.customer_hk as sat_customer_details_pk,
    v.load_datetime as sat_customer_details_ldts
from versions as v
inner join {{ ref('as_of_dates') }} as d
    on d.as_of_date >= v.load_datetime
    and (v.next_load_datetime is null or d.as_of_date < v.next_load_datetime)
