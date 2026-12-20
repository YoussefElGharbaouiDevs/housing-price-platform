{{ config(materialized='view') }}

-- Silver listings: cleaned, typed and deduplicated by ingestion/silver.py
SELECT
    city, state, zip_code, price, bedrooms, bathrooms, sqft, acre_lot, street, status, prev_sold_date
FROM {{ source('silver', 'listings') }}
