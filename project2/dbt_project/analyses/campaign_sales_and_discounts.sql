SELECT c.is_campaign,
       ROUND(SUM(s.sales_amount), 2) AS total_sales_eur,
       ROUND(100.0 * SUM(s.sales_amount)
             / NULLIF(SUM(SUM(s.sales_amount)) OVER (), 0), 2) AS sales_share_pct,
       ROUND(SUM(s.discount_amount), 2) AS total_discount_eur
FROM {{ source('warehouse', 'fact_sales') }} s
JOIN {{ source('warehouse', 'dim_campaign') }} c ON c.campaign_key = s.campaign_key
GROUP BY c.is_campaign
ORDER BY c.is_campaign DESC;
