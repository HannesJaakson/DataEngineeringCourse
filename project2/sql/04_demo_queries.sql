-- Project 2 demo queries for the Gold warehouse.
-- Run after dbt has built the dw tables.

-- 1. Daily sales, receipt count and average basket value
SELECT d.full_date,
       ROUND(SUM(s.sales_amount), 2) AS total_sales_eur,
       COUNT(DISTINCT s.receipt_id) AS receipt_count,
       ROUND(
           SUM(s.sales_amount) / NULLIF(COUNT(DISTINCT s.receipt_id), 0),
           2
       ) AS avg_basket_value_eur
FROM dw.fact_sales s
JOIN dw.dim_date d ON d.date_key = s.date_key
GROUP BY d.full_date
ORDER BY d.full_date;

-- 2. Sales by product segment, using the product version valid on the sale date
SELECT p.segment_code,
       COALESCE(p.segment_name, 'Unknown') AS segment_name,
       ROUND(SUM(s.sales_amount), 2) AS total_sales_eur
FROM dw.fact_sales s
JOIN dw.dim_product p ON p.product_key = s.product_key
GROUP BY p.segment_code, p.segment_name
ORDER BY total_sales_eur DESC;

-- 3. Campaign sales share, total discounts and campaign-attributed discounts
WITH campaign_discount AS (
    SELECT d.sales_line_key,
           SUM(d.discount_amount) AS campaign_discount_eur
    FROM dw.fact_sales_discount d
    JOIN dw.dim_campaign c ON c.campaign_key = d.campaign_key
    WHERE c.is_campaign
    GROUP BY d.sales_line_key
)
SELECT s.has_campaign_discount,
       ROUND(SUM(s.sales_amount), 2) AS total_sales_eur,
       ROUND(
           100.0 * SUM(s.sales_amount)
           / NULLIF(SUM(SUM(s.sales_amount)) OVER (), 0),
           2
       ) AS sales_share_pct,
       ROUND(SUM(s.discount_amount), 2) AS total_discount_eur,
       ROUND(COALESCE(SUM(cd.campaign_discount_eur), 0), 2) AS campaign_discount_eur
FROM dw.fact_sales s
LEFT JOIN campaign_discount cd ON cd.sales_line_key = s.sales_line_key
GROUP BY s.has_campaign_discount
ORDER BY s.has_campaign_discount DESC;

-- 4. Average daily sales by public holiday status
WITH daily_sales AS (
    SELECT d.full_date,
           CASE
               WHEN d.is_public_holiday THEN 'Public holiday'
               WHEN d.is_day_before_holiday THEN 'Day before holiday'
               ELSE 'Other day'
           END AS day_type,
           SUM(s.sales_amount) AS sales_eur
    FROM dw.fact_sales s
    JOIN dw.dim_date d ON d.date_key = s.date_key
    GROUP BY d.full_date, d.is_public_holiday, d.is_day_before_holiday
)
SELECT day_type,
       COUNT(*) AS days_with_sales,
       ROUND(AVG(sales_eur), 2) AS avg_daily_sales_eur
FROM daily_sales
GROUP BY day_type
ORDER BY day_type;

-- 5. Average hourly sales in rainy and dry hours with recorded precipitation
WITH hourly_sales AS (
    SELECT s.date_key,
           s.sale_hour,
           st.weather_station_key,
           SUM(s.sales_amount) AS sales_eur
    FROM dw.fact_sales s
    JOIN dw.dim_store st ON st.store_key = s.store_key
    GROUP BY s.date_key, s.sale_hour, st.weather_station_key
)
SELECT CASE WHEN w.precipitation_mm > 0 THEN 'Rainy' ELSE 'Dry' END AS weather,
       COUNT(*) AS hours_with_sales,
       ROUND(AVG(h.sales_eur), 2) AS avg_hourly_sales_eur
FROM hourly_sales h
JOIN dw.fact_weather_hourly w
  ON w.date_key = h.date_key
 AND w.hour_of_day = h.sale_hour
 AND w.weather_station_key = h.weather_station_key
WHERE w.precipitation_mm IS NOT NULL
GROUP BY 1
ORDER BY 1;