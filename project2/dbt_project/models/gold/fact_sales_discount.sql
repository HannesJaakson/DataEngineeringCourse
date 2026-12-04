-- Grain: one discount entry on one sales line. Incremental like fact_sales.
{{ config(materialized='incremental', incremental_strategy='delete+insert', unique_key='date_key') }}

select
    {{ surrogate_key(['d.src_file_name', 'd.src_line_id', 'd.discount_no']) }} as sales_discount_key,
    {{ surrogate_key(['d.src_file_name', 'd.src_line_id']) }} as sales_line_key,
    d.discount_no,
    {{ date_key('d.batch_date') }} as date_key,
    {{ surrogate_key(['d.store_id']) }} as store_key,
    t.discount_type_key,
    {{ surrogate_key(["coalesce(d.campaign_code, 'NONE')"]) }} as campaign_key,
    d.manual_discount_type,
    d.discount_amount
from {{ ref('silver_pos_discount') }} as d
left join {{ ref('dim_discount_type') }} as t
    on t.discount_category = d.discount_category
where {{ batch_date_filter('d.batch_date') }}
