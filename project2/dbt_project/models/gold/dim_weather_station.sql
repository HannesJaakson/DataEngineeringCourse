-- One row per weather station: stations assigned to stores and stations with loaded observations.
with stations as (
    select weather_station_code as station_code, cast(null as text) as station_name from {{ ref('stores') }}
    union all
    select station_code, station_name from {{ ref('silver_weather_hourly') }}
)

select
    {{ surrogate_key(['station_code']) }} as weather_station_key,
    station_code,
    max(station_name) as station_name
from stations
group by station_code
