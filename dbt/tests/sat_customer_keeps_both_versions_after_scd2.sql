-- Once more than one load has run, some customer must hold an old and a new satellite version with different
-- addresses (every change batch moves 1% of customers), and the older version must still be there.
with loads as (
    select count(distinct load_datetime) as load_count
    from {{ ref('sat_customer_details') }}
),

changed as (
    select customer_hk
    from {{ ref('sat_customer_details') }}
    group by customer_hk
    having count(*) > 1 and count(distinct address) > 1 and count(distinct hashdiff) = count(*)
)

select load_count
from loads
where load_count > 1 and not exists (select 1 from changed)
