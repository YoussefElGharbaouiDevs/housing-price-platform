{{ config(materialized='view') }}

-- Silver FRED indicators: one value per series and date
SELECT observation_date, indicator_value, series_id
FROM {{ source('silver', 'economic_indicators') }}
