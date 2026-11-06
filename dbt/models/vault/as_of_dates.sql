{{ config(materialized='table') }}

-- PIT snapshot dates: every business date that carries a booking.
select distinct cast(booking_date as timestamp) as as_of_date
from {{ ref('sat_transaction_details') }}
