{#-
  Product history (SCD Type 2) for dim_product.

  Each run snapshots the products sold on var batch_date. updated_at is that day, so a new
  version is dated by the business day, not by when dbt ran. Days must be snapshotted in order:
  for a day that is not newer than the latest snapshotted day, changes to existing products are
  skipped, because inserting them would close the current version before it started; products
  never seen before are still added. Facts for such a late day use the versions that exist.
  Without batch_date the snapshot does nothing.
-#}
{% snapshot product_snapshot %}

{{
    config(
        target_schema='snapshots',
        unique_key='product_code',
        strategy='check',
        check_cols=['product_name', 'segment_code', 'segment_name'],
        updated_at='observed_on',
    )
}}

{%- set batch_date = var('batch_date') -%}
{%- set existing = load_relation(this) -%}

with sold_that_day as (
    select
        product_code,
        sku_id,
        product_name,
        segment_code,
        segment_name,
        cast(batch_date as timestamp) as observed_on,
        row_number() over (partition by product_code order by sale_ts desc, src_line_id desc) as latest
    from {{ ref('silver_pos_sales_line') }}
    where
    {%- if batch_date is none %}
        false
    {%- else %}
        batch_date = cast('{{ batch_date }}' as date)
        {%- if existing is not none %}
        and (
            -- a newer day: track changes and new products
            cast('{{ batch_date }}' as date) > (select coalesce(max(dbt_updated_at), '1900-01-01')::date from {{ this }})
            -- a late day: only add products the snapshot has never seen
            or product_code not in (select product_code from {{ this }})
        )
        {%- endif %}
    {%- endif %}
)

select product_code, sku_id, product_name, segment_code, segment_name, observed_on
from sold_that_day
where latest = 1

{% endsnapshot %}
