-- A receipt's payments should equal its sales lines. Cash rounding allows up to 0.02 EUR.
{{ config(severity='warn') }}

with sales as (
    select receipt_id, sum(sales_amount) as sales_eur from {{ ref('fact_sales') }} group by receipt_id
),

payments as (
    select receipt_id, sum(amount) as paid_eur from {{ ref('fact_payment') }} group by receipt_id
)

select receipt_id, s.sales_eur, p.paid_eur
from sales s
full join payments p using (receipt_id)
where abs(coalesce(p.paid_eur, 0) - coalesce(s.sales_eur, 0)) > 0.02
