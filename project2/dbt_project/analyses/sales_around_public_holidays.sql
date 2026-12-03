WITH daily_sales AS (
    SELECT d.full_date,
           CASE
               WHEN d.is_public_holiday THEN 'Public holiday'
               WHEN d.is_day_before_holiday THEN 'Day before holiday'
               ELSE 'Other day'
           END AS day_type,
           SUM(s.sales_amount) AS sales_eur
    FROM {{ source('warehouse', 'fact_sales') }} s
    JOIN {{ source('warehouse', 'dim_date') }} d ON d.date_key = s.date_key
    GROUP BY d.full_date, d.is_public_holiday, d.is_day_before_holiday
)
SELECT day_type,
       COUNT(*) AS days_with_sales,
       ROUND(AVG(sales_eur), 2) AS avg_daily_sales_eur
FROM daily_sales
GROUP BY day_type
ORDER BY day_type;
