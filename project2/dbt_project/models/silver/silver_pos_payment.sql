-- One row per payment line on a receipt.
select
    src_file_name,
    src_payment_id,
    batch_date,
    store_id,
    till_no,
    receipt_no,
    store_id || '-' || till_no || '-' || receipt_no || '-' || to_char(batch_date, 'YYYYMMDD') as receipt_id,
    payment_line_no,
    payment_ts,
    payment_method_code,
    amount,
    loaded_at
from {{ source('bronze', 'pos_payment_line') }}
