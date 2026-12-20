{{ config(
    materialized='table',
    post_hook="COMMIT; DROP TABLE IF EXISTS pg.public.gold_economic_trends; CREATE TABLE pg.public.gold_economic_trends AS SELECT * FROM {{ this }}; BEGIN TRANSACTION;"
) }}

-- Monthly average of each FRED indicator
SELECT
    series_id,
    CAST(DATE_TRUNC('month', observation_date) AS DATE) AS month,
    ROUND(AVG(indicator_value), 3) AS indicator_value
FROM {{ ref('stg_economic_indicators') }}
GROUP BY 1, 2
ORDER BY 1, 2
