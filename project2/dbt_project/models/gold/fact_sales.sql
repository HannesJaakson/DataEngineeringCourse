-- Grain: one product line on one receipt. Incremental: a run replaces the day in var batch_date.
{{ config(materialized='incremental', incremental_strategy='delete+insert', unique_key='date_key') }}

select
    {{ surrogate_key(['s.src_file_name', 's.src_line_id']) }} as sales_line_key,
    {{ date_key('s.batch_date') }} as date_key,
    {{ surrogate_key(['s.store_id']) }} as store_key,
    p.product_key,
    s.receipt_id,
    s.till_no,
    s.receipt_line_no,
    s.sale_ts,
    s.sale_hour,
    s.has_loyalty_card,
    s.quantity,
    s.sales_amount,
    s.regular_price,
    s.discount_amount,
    s.has_campaign_discount,
    s.vat_rate,
    s.is_return,
    s.src_file_name,
    s.src_line_id
from {{ ref('silver_pos_sales_line') }} as s
left join {{ ref('dim_product') }} as p
    on p.product_code = s.product_code
    and s.batch_date >= p.valid_from
    and s.batch_date < p.valid_to
where {{ batch_date_filter('s.batch_date') }}
