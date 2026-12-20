{{ config(
    materialized='table',
    post_hook="COMMIT; DROP TABLE IF EXISTS pg.public.gold_market_mix; CREATE TABLE pg.public.gold_market_mix AS SELECT * FROM {{ this }}; BEGIN TRANSACTION;"
) }}

-- How each state's listings split by status, price and bedrooms.
-- Long format, so the web app can total any set of states.
WITH listings AS (
    SELECT state, status, price, bedrooms
    FROM {{ ref('stg_listings') }}
),

labelled AS (
    SELECT
        state,
        'status' AS dimension,
        CASE status
            WHEN 'for_sale' THEN 'For sale'
            WHEN 'sold' THEN 'Sold'
            WHEN 'ready_to_build' THEN 'Ready to build'
            ELSE 'Other'
        END AS label,
        CASE status WHEN 'for_sale' THEN 1 WHEN 'sold' THEN 2 WHEN 'ready_to_build' THEN 3 ELSE 4 END AS sort_order
    FROM listings

    UNION ALL

    SELECT
        state,
        'price',
        CASE
            WHEN price < 100000 THEN 'Under $100K'
            WHEN price < 250000 THEN '$100K-$250K'
            WHEN price < 500000 THEN '$250K-$500K'
            WHEN price < 750000 THEN '$500K-$750K'
            WHEN price < 1000000 THEN '$750K-$1M'
            ELSE '$1M and over'
        END,
        CASE
            WHEN price < 100000 THEN 1
            WHEN price < 250000 THEN 2
            WHEN price < 500000 THEN 3
            WHEN price < 750000 THEN 4
            WHEN price < 1000000 THEN 5
            ELSE 6
        END
    FROM listings

    UNION ALL

    SELECT
        state,
        'bedrooms',
        CASE WHEN bedrooms >= 5 THEN '5 or more' WHEN bedrooms = 1 THEN '1 bedroom' ELSE CAST(bedrooms AS VARCHAR) || ' bedrooms' END,
        LEAST(bedrooms, 5)
    FROM listings
    WHERE bedrooms >= 1
)

SELECT state, dimension, label, sort_order, COUNT(*) AS total_listings
FROM labelled
GROUP BY state, dimension, label, sort_order
