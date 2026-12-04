-- Every hour with sales should have all four weather measurements at the store's station.
-- Missing weather is reported as a warning; such hours drop out of the weather analysis.
{{ config(severity='warn') }}

with sales_hours as (
    select distinct f.date_key, f.sale_hour, s.store_id, s.weather_station_key
    from {{ ref('fact_sales') }} f
    join {{ ref('dim_store') }} s on s.store_key = f.store_key
)

select h.store_id, h.date_key, h.sale_hour
from sales_hours h
left join {{ ref('fact_weather_hourly') }} w
    on w.weather_station_key = h.weather_station_key
    and w.date_key = h.date_key
    and w.hour_of_day = h.sale_hour
where w.air_temp_c is null
   or w.precipitation_mm is null
   or w.wind_speed_ms is null
   or w.rel_humidity_pct is null
