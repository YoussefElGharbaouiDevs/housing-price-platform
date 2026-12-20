{{ config(
    materialized='table',
    post_hook="COMMIT; DROP TABLE IF EXISTS pg.public.live_listings_batch; CREATE TABLE pg.public.live_listings_batch AS SELECT * FROM {{ this }}; BEGIN TRANSACTION;"
) }}

-- Batch path's view of the live listings. ingestion/merge_live.py publishes it.
SELECT * FROM {{ ref('stg_live_listings') }}
