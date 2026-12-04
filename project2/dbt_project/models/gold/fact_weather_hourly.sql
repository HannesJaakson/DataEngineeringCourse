-- Grain: one weather station and one local hour. Joined to sales on date_key, hour and the
-- store's weather station (drill-across). Incremental: a run replaces the local day in var batch_date.
{{ config(materialized='incremental', incremental_strategy='delete+insert', unique_key='date_key') }}

select
    {{ surrogate_key(['station_code', 'observation_date', 'observation_hour']) }} as weather_hour_key,
    {{ date_key('observation_date') }} as date_key,
    observation_hour as hour_of_day,
    {{ surrogate_key(['station_code']) }} as weather_station_key,
    observed_at_utc,
    air_temp_c,
    precipitation_mm,
    wind_speed_ms,
    rel_humidity_pct,
    precipitation_mm > 0 as is_rainy
from {{ ref('silver_weather_hourly') }}
where {{ batch_date_filter('observation_date') }}
