-- 5. Average hourly sales in rainy and dry hours. Sales and weather are separate facts, joined
-- (drill-across) on date, hour and the store's weather station. Hours without sales or with
-- missing precipitation are excluded.
WITH hourly_sales AS (
    SELECT s.date_key,
           s.sale_hour,
           st.weather_station_key,
           SUM(s.sales_amount) AS sales_eur
    FROM {{ ref('fact_sales') }} s
    JOIN {{ ref('dim_store') }} st ON st.store_key = s.store_key
    GROUP BY s.date_key, s.sale_hour, st.weather_station_key
)
SELECT CASE WHEN w.precipitation_mm > 0 THEN 'Rainy' ELSE 'Dry' END AS weather,
       COUNT(*) AS hours_with_sales,
       ROUND(AVG(h.sales_eur), 2) AS avg_hourly_sales_eur
FROM hourly_sales h
JOIN {{ ref('fact_weather_hourly') }} w
  ON w.date_key = h.date_key
 AND w.hour_of_day = h.sale_hour
 AND w.weather_station_key = h.weather_station_key
WHERE w.precipitation_mm IS NOT NULL
GROUP BY 1
ORDER BY 1;
