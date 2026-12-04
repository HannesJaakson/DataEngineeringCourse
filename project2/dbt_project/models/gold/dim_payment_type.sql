-- One row per payment method code allowed by the XSD (static).
select
    payment_type_code as payment_type_key,
    payment_type_name,
    payment_group
from {{ ref('payment_types') }}
