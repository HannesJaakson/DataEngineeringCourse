-- One row per store (SCD Type 1). Attributes come from the stores seed.
select
    {{ surrogate_key(['store_id']) }} as store_key,
    store_id,
    store_name,
    weather_station_code,
    {{ surrogate_key(['weather_station_code']) }} as weather_station_key
from {{ ref('stores') }}
