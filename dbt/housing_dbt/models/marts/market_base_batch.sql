{{ config(
    materialized='table',
    post_hook="COMMIT; DROP TABLE IF EXISTS pg.public.market_base_batch; CREATE TABLE pg.public.market_base_batch AS SELECT * FROM {{ this }}; BEGIN TRANSACTION;"
) }}

-- Historical dataset per state, in a form that live listings can be added to.
SELECT
    COALESCE(state, 'Unknown') AS state,
    COUNT(*) AS listings,
    SUM(price) AS price_sum
FROM {{ ref('stg_listings') }}
GROUP BY 1
