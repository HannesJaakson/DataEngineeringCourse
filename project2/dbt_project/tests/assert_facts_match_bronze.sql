-- Lost or multiplied rows: per day, row counts and amounts of the POS facts must equal bronze.
with bronze_days as (
    select 'fact_sales' as fact, batch_date, count(*) as row_count, sum(sales_amount) as amount
    from {{ source('bronze', 'pos_sales_line') }} group by batch_date
    union all
    select 'fact_sales_discount', batch_date, count(*), sum(discount_amount)
    from {{ ref('silver_pos_discount') }} group by batch_date
    union all
    select 'fact_payment', batch_date, count(*), sum(amount)
    from {{ source('bronze', 'pos_payment_line') }} group by batch_date
),

gold_days as (
    select 'fact_sales' as fact, d.full_date as batch_date, count(*) as row_count, sum(f.sales_amount) as amount
    from {{ ref('fact_sales') }} f join {{ ref('dim_date') }} d on d.date_key = f.date_key group by d.full_date
    union all
    select 'fact_sales_discount', d.full_date, count(*), sum(f.discount_amount)
    from {{ ref('fact_sales_discount') }} f join {{ ref('dim_date') }} d on d.date_key = f.date_key group by d.full_date
    union all
    select 'fact_payment', d.full_date, count(*), sum(f.amount)
    from {{ ref('fact_payment') }} f join {{ ref('dim_date') }} d on d.date_key = f.date_key group by d.full_date
)

select fact, batch_date, b.row_count as bronze_rows, g.row_count as gold_rows, b.amount as bronze_amount, g.amount as gold_amount
from bronze_days b
full join gold_days g using (fact, batch_date)
where b.row_count is distinct from g.row_count or b.amount is distinct from g.amount
