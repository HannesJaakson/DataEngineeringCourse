-- One row per calendar day 2009-2050, from the d_date_fixed seed.
select
    {{ date_key('srcdate') }} as date_key,
    srcdate as full_date,
    cast(extract(year from srcdate) as smallint) as year,
    cast(extract(quarter from srcdate) as smallint) as quarter,
    cast(extract(month from srcdate) as smallint) as month,
    to_char(srcdate, 'FMMonth') as month_name,
    cast(extract(isoyear from srcdate) as smallint) as iso_year,
    cast(extract(week from srcdate) as smallint) as iso_week,
    cast(extract(day from srcdate) as smallint) as day_of_month,
    cast(extract(isodow from srcdate) as smallint) as day_of_week,
    to_char(srcdate, 'FMDay') as day_name,
    extract(isodow from srcdate) in (6, 7) as is_weekend,
    isworkday = 1 as is_workday,
    isholiday = 1 as is_public_holiday,
    coalesce(lead(isholiday) over (order by srcdate) = 1, false) as is_day_before_holiday
from {{ ref('d_date_fixed') }}
