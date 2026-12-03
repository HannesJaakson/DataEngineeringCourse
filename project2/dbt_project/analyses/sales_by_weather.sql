WITH hourly_sales AS (
    SELECT w.observation_ts,
           CASE WHEN w.precipitation_mm > 0 THEN 'Rainy' ELSE 'Dry' END AS weather,
           SUM(s.sales_amount) AS sales_eur
    FROM {{ source('warehouse', 'fact_sales') }} s
    JOIN {{ source('warehouse', 'dim_weather') }} w ON w.weather_key = s.weather_key
    WHERE w.precipitation_mm IS NOT NULL
    GROUP BY w.observation_ts, w.precipitation_mm
)
SELECT weather,
       COUNT(*) AS hours_with_sales,
       ROUND(AVG(sales_eur), 2) AS avg_hourly_sales_eur
FROM hourly_sales
GROUP BY weather
ORDER BY weather;
