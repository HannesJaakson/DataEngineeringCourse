-- One row per product version (SCD Type 2), from product_snapshot.
-- The first version of each product is valid from 1900-01-01, so a sales line from a late-arriving
-- day before the product was first snapshotted still finds a version. valid_to is exclusive.
select
    dbt_scd_id as product_key,
    product_code,
    sku_id,
    product_name,
    segment_code,
    segment_name,
    case
        when row_number() over (partition by product_code order by dbt_valid_from) = 1 then date '1900-01-01'
        else cast(dbt_valid_from as date)
    end as valid_from,
    coalesce(cast(dbt_valid_to as date), date '9999-12-31') as valid_to,
    dbt_valid_to is null as is_current,
    cast(dbt_valid_from as date) as version_seen_on
from {{ ref('product_snapshot') }}
