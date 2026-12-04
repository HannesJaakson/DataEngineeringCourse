-- 2. Sales by product segment, using the product version valid on the day of sale.
SELECT p.segment_code,
       COALESCE(p.segment_name, 'Unknown') AS segment_name,
       ROUND(SUM(s.sales_amount), 2) AS total_sales_eur
FROM {{ ref('fact_sales') }} s
JOIN {{ ref('dim_product') }} p ON p.product_key = s.product_key
GROUP BY p.segment_code, p.segment_name
ORDER BY total_sales_eur DESC;
