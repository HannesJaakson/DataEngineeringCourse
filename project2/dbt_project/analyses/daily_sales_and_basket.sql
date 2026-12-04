-- 1. Daily total sales, receipt count and average basket value.
SELECT d.full_date,
       ROUND(SUM(s.sales_amount), 2) AS total_sales_eur,
       COUNT(DISTINCT s.receipt_id) AS receipt_count,
       ROUND(SUM(s.sales_amount)
             / NULLIF(COUNT(DISTINCT s.receipt_id), 0), 2) AS avg_basket_value_eur
FROM {{ ref('fact_sales') }} s
JOIN {{ ref('dim_date') }} d ON d.date_key = s.date_key
GROUP BY d.full_date
ORDER BY d.full_date;
