-- One row per station and local (Europe/Tallinn) hour, with the four measurements as columns.
-- On the autumn clock change the local hour 03:00 occurs twice; its two UTC hours are combined
-- (averages, precipitation summed) so every local hour has one row.
with observations as (
    select
        station_code,
        station_name,
        observed_at,
        date_trunc('hour', observed_at at time zone 'Europe/Tallinn') as observed_local,
        element_code,
        value
    from {{ source('bronze', 'weather_hourly') }}
)

select
    station_code,
    max(station_name) as station_name,
    cast(observed_local as date) as observation_date,
    cast(extract(hour from observed_local) as smallint) as observation_hour,
    min(observed_at) as observed_at_utc,
    avg(value) filter (where element_code = 'TA') as air_temp_c,
    sum(value) filter (where element_code = 'PR1H') as precipitation_mm,
    avg(value) filter (where element_code = 'WS10M') as wind_speed_ms,
    avg(value) filter (where element_code = 'RH') as rel_humidity_pct
from observations
group by station_code, observed_local
