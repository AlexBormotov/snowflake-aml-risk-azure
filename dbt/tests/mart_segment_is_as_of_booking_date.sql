-- The mart's segment must be the customer's satellite version current on the booking date: the latest version
-- loaded on or before that date. Checked directly against the satellite, not through the PIT.
with versions as (
    select h.customer_id, s.segment, s.load_datetime
    from {{ ref('sat_customer_details') }} as s
    inner join {{ ref('hub_customer') }} as h on h.customer_hk = s.customer_hk
),

expected as (
    select
        m.customer_id,
        m.account_id,
        m.booking_date,
        m.segment as mart_segment,
        v.segment as expected_segment,
        row_number() over (
            partition by m.account_id, m.booking_date order by v.load_datetime desc
        ) as version_rank
    from {{ ref('mart_customer_account_daily') }} as m
    inner join versions as v
        on v.customer_id = m.customer_id and v.load_datetime <= cast(m.booking_date as timestamp)
)

select customer_id, account_id, booking_date, mart_segment, expected_segment
from expected
where version_rank = 1 and mart_segment <> expected_segment
