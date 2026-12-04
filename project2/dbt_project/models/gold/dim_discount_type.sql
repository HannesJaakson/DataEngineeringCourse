-- One row per discount category allowed by the XSD (static).
select
    discount_type_code as discount_type_key,
    discount_category,
    discount_category_eng,
    discount_group
from {{ ref('discount_categories') }}
