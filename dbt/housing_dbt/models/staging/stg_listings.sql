{{ config(materialized='view') }}

-- Every load is a full snapshot of the CSV, so only the latest one is used.
-- The load timestamp comes from the path:
--   dataset/load_id=20261220_161139/part-*.parquet  (Spark)
--   dataset/housing_20260520_133358.parquet         (older pandas loads)
WITH all_loads AS (
    SELECT
        *,
        regexp_extract(filename, '\d{8}_\d{6}') AS load_id
    FROM read_parquet(
        's3://bronze/dataset/**/*.parquet',
        filename = true,
        union_by_name = true,
        hive_partitioning = false
    )
),

raw_data AS (
    SELECT *
    FROM all_loads
    WHERE load_id = (
        SELECT MAX(regexp_extract(file, '\d{8}_\d{6}'))
        FROM glob('s3://bronze/dataset/**/*.parquet')
    )
)

SELECT
    TRY_CAST(city AS VARCHAR) AS city,
    TRY_CAST(state AS VARCHAR) AS state,
    TRY_CAST(zip_code AS VARCHAR) AS zip_code,
    TRY_CAST(price AS DOUBLE) AS price,
    TRY_CAST(bed AS INT) AS bedrooms,
    TRY_CAST(bath AS DOUBLE) AS bathrooms,
    TRY_CAST(house_size AS DOUBLE) AS sqft,
    TRY_CAST(acre_lot AS DOUBLE) AS acre_lot,
    TRY_CAST(street AS BIGINT) AS street,
    TRY_CAST(status AS VARCHAR) AS status,
    TRY_CAST(prev_sold_date AS DATE) AS prev_sold_date
FROM raw_data
WHERE price IS NOT NULL
