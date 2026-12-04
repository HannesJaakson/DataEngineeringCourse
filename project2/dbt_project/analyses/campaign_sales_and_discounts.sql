-- 3. Share of sales on lines with a campaign discount, and the discount given on those lines and on the rest.
-- campaign_discount_eur is the part of the discount that came from campaigns (fact_sales_discount).
WITH campaign_discount AS (
    SELECT d.sales_line_key,
           SUM(d.discount_amount) AS campaign_discount_eur
    FROM {{ ref('fact_sales_discount') }} d
    JOIN {{ ref('dim_campaign') }} c ON c.campaign_key = d.campaign_key
    WHERE c.is_campaign
    GROUP BY d.sales_line_key
)
SELECT s.has_campaign_discount,
       ROUND(SUM(s.sales_amount), 2) AS total_sales_eur,
       ROUND(100.0 * SUM(s.sales_amount)
             / NULLIF(SUM(SUM(s.sales_amount)) OVER (), 0), 2) AS sales_share_pct,
       ROUND(SUM(s.discount_amount), 2) AS total_discount_eur,
       ROUND(COALESCE(SUM(cd.campaign_discount_eur), 0), 2) AS campaign_discount_eur
FROM {{ ref('fact_sales') }} s
LEFT JOIN campaign_discount cd ON cd.sales_line_key = s.sales_line_key
GROUP BY s.has_campaign_discount
ORDER BY s.has_campaign_discount DESC;
