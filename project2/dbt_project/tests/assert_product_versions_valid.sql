-- SCD2 rules for dim_product: each version ends after it starts, versions of a product do not
-- overlap, and each product has exactly one current version.
with versions as (
    select
        product_code, product_key, valid_from, valid_to, is_current,
        lead(valid_from) over (partition by product_code order by valid_from) as next_valid_from
    from {{ ref('dim_product') }}
)

select product_code, product_key, 'version ends before it starts' as problem
from versions where valid_to <= valid_from
union all
select product_code, product_key, 'overlaps the next version'
from versions where next_valid_from is not null and valid_to > next_valid_from
union all
select product_code, null, 'not exactly one current version'
from versions group by product_code having count(*) filter (where is_current) <> 1
