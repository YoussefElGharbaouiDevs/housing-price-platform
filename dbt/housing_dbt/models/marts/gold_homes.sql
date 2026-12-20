{{ config(
    materialized='table',
    post_hook="COMMIT; DROP INDEX IF EXISTS pg.public.gold_homes_zip_idx; DROP TABLE IF EXISTS pg.public.gold_homes; CREATE TABLE pg.public.gold_homes AS SELECT * FROM {{ this }}; CREATE INDEX gold_homes_zip_idx ON pg.public.gold_homes (zip_code, bedrooms); BEGIN TRANSACTION;"
) }}

-- One row per home, used to train the price model (see ml/) and, through the
-- index, to look up similar homes in the web app (see web/).
-- The index is dropped by name first: DuckDB does not notice it going with the table.
-- Drops land (no beds, baths or size) and implausible values.
WITH usable AS (
    SELECT *
    FROM {{ ref('stg_listings') }}
    WHERE price BETWEEN 10000 AND 10000000
      AND street IS NOT NULL
      AND city IS NOT NULL
      AND state IS NOT NULL
      AND zip_code IS NOT NULL
      AND zip_code <> '00000'
      AND bedrooms BETWEEN 1 AND 10
      AND bathrooms BETWEEN 1 AND 10
      AND sqft BETWEEN 200 AND 15000
      AND price / sqft BETWEEN 20 AND 3000
),

-- The same home is often listed as both for_sale and sold: keep the sale
ranked AS (
    SELECT
        *,
        ROW_NUMBER() OVER (
            PARTITION BY street, city, state, zip_code, bedrooms, bathrooms, sqft
            ORDER BY (status = 'sold') DESC, prev_sold_date DESC NULLS LAST, price
        ) AS rn
    FROM usable
)

SELECT
    street, city, state, zip_code, status,
    bedrooms, bathrooms, sqft, acre_lot, price
FROM ranked
WHERE rn = 1
