-- Oracle from the satellite history, independent of the mart's own SQL:
--   * every date's mart total equals the sum of the latest live transaction versions booked on it;
--   * dates of the initial load untouched by a correction or delete still equal their initial-load total,
--     so a backdated correction changes its own booking date and no other.
-- Also fails when change loads ran but no transaction was corrected, since the test would then prove nothing.
with versions as (
    select
        s.transaction_hk,
        s.booking_date,
        s.amount_minor,
        s._is_deleted,
        s.load_datetime,
        min(s.load_datetime) over () as first_load,
        row_number() over (partition by s.transaction_hk order by s.load_datetime desc) as version_rank,
        count(*) over (partition by s.transaction_hk) as version_count
    from {{ ref('sat_transaction_details') }} as s
),

latest_by_date as (
    select booking_date, sum(amount_minor) as amount_minor
    from versions
    where version_rank = 1 and not _is_deleted
    group by booking_date
),

touched_dates as (
    select distinct booking_date from versions where version_count > 1
),

initial_by_date as (
    select booking_date, sum(amount_minor) as amount_minor
    from versions
    where load_datetime = first_load and not _is_deleted
    group by booking_date
),

mart_by_date as (
    select booking_date, sum(debit_amount_minor) as amount_minor
    from {{ ref('mart_customer_account_daily') }}
    group by booking_date
),

load_count as (
    select count(distinct load_datetime) as loads from versions
)

select 'mart differs from latest versions' as problem, l.booking_date
from latest_by_date as l
left join mart_by_date as m on m.booking_date = l.booking_date
where m.amount_minor is null or m.amount_minor <> l.amount_minor

union all

select 'untouched initial date changed' as problem, i.booking_date
from initial_by_date as i
inner join mart_by_date as m on m.booking_date = i.booking_date
where i.booking_date not in (select booking_date from touched_dates)
    and m.amount_minor <> i.amount_minor

union all

select 'no correction to test' as problem, null as booking_date
from load_count
where loads > 1 and not exists (select 1 from touched_dates)
