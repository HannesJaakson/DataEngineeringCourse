-- Grain: one payment line of a receipt. Linked to fact_sales through receipt_id. Incremental like fact_sales.
{{ config(materialized='incremental', incremental_strategy='delete+insert', unique_key='date_key') }}

select
    {{ surrogate_key(['src_file_name', 'src_payment_id']) }} as payment_line_key,
    {{ date_key('batch_date') }} as date_key,
    {{ surrogate_key(['store_id']) }} as store_key,
    payment_method_code as payment_type_key,
    receipt_id,
    payment_line_no,
    payment_ts,
    amount,
    src_file_name,
    src_payment_id
from {{ ref('silver_pos_payment') }}
where {{ batch_date_filter('batch_date') }}
