{{ config(materialized='view') }}

-- Newest version of each live listing, from the changes captured by Debezium.
-- Deleted listings are kept and marked. Empty until the first change is stored.
{% set files = "s3://bronze/cdc_listings/*.parquet" %}
{% set has_files = execute and run_query("SELECT COUNT(*) FROM glob('" ~ files ~ "')").columns[0].values()[0] > 0 %}

{% if has_files %}
SELECT listing_id, status, price, bedrooms, bathrooms, sqft, city, state, zip_code, is_deleted, changed_at, lsn
FROM read_parquet('{{ files }}')
WHERE listing_id IS NOT NULL AND lsn IS NOT NULL
QUALIFY ROW_NUMBER() OVER (PARTITION BY listing_id ORDER BY lsn DESC, "offset" DESC) = 1
{% else %}
SELECT
    NULL::VARCHAR AS listing_id, NULL::VARCHAR AS status, NULL::DOUBLE AS price, NULL::INT AS bedrooms,
    NULL::INT AS bathrooms, NULL::INT AS sqft, NULL::VARCHAR AS city, NULL::VARCHAR AS state,
    NULL::VARCHAR AS zip_code, NULL::BOOLEAN AS is_deleted, NULL::TIMESTAMPTZ AS changed_at, NULL::BIGINT AS lsn
WHERE FALSE
{% endif %}
