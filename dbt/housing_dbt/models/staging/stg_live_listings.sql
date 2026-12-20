{{ config(materialized='view') }}

-- Silver live listings: newest version of each, with deleted ones marked
SELECT listing_id, status, price, bedrooms, bathrooms, sqft, city, state, zip_code, is_deleted, changed_at, lsn
FROM {{ source('silver', 'live_listings') }}
