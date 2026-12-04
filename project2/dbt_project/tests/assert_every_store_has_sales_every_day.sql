-- A store with no sales on a day inside the loaded period usually means its file was quarantined
-- or not loaded yet. Reported as a warning so the other stores still build.
{{ config(severity='warn') }}

with period as (
    select min(date_key) as first_day, max(date_key) as last_day from {{ ref('fact_sales') }}
),

expected as (
    select s.store_key, s.store_id, d.date_key, d.full_date
    from {{ ref('dim_store') }} s
    cross join {{ ref('dim_date') }} d
    cross join period p
    where d.date_key between p.first_day and p.last_day
)

select e.store_id, e.full_date
from expected e
where not exists (
    select 1 from {{ ref('fact_sales') }} f
    where f.store_key = e.store_key and f.date_key = e.date_key
)
