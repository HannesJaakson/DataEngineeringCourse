-- One row per discount entry on a sales line, unpacked from the discount_details JSON.
select
    s.src_file_name,
    s.src_line_id,
    cast(d.discount_no as integer) as discount_no,
    s.batch_date,
    s.store_id,
    d.discount ->> 'tyyp' as discount_category,
    cast(d.discount ->> 'allahind' as numeric) as discount_amount,
    d.discount ->> 'kampaania_kood' as campaign_code,
    cast(d.discount ->> 'allahindluse_tyyp' as smallint) as manual_discount_type
from {{ source('bronze', 'pos_sales_line') }} as s
cross join lateral jsonb_array_elements(s.discount_details) with ordinality as d (discount, discount_no)
