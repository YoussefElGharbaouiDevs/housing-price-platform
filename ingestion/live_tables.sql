-- Serving layer of the Lambda architecture, in the warehouse.
-- Run by both the streaming job and the daily merge; safe to run again.
-- lsn is the source database's own change number: the highest one is the newest version.

-- Batch path: every live listing absorbed by the last daily run
CREATE TABLE IF NOT EXISTS serving_listings (
    listing_id  text PRIMARY KEY,
    status      text,
    price       double precision,
    bedrooms    int,
    bathrooms   int,
    sqft        int,
    city        text,
    state       text,
    zip_code    text,
    is_deleted  boolean NOT NULL,
    changed_at  timestamptz NOT NULL,
    lsn         bigint NOT NULL
);

-- Speed path: changes the batch path has not absorbed yet
CREATE TABLE IF NOT EXISTS speed_listings (LIKE serving_listings INCLUDING ALL);

-- Historical dataset, per state, from the last daily run
CREATE TABLE IF NOT EXISTS serving_market_base (
    state      text PRIMARY KEY,
    listings   bigint NOT NULL,
    price_sum  double precision NOT NULL
);

CREATE TABLE IF NOT EXISTS serving_merges (
    merged_at      timestamptz PRIMARY KEY DEFAULT now(),
    live_listings  int NOT NULL,
    absorbed       int NOT NULL
);

-- The last day of changes, for the live page
CREATE TABLE IF NOT EXISTS speed_events (
    listing_id    text NOT NULL,
    lsn           bigint NOT NULL,
    event         text NOT NULL,
    price         double precision,
    old_price     double precision,
    bedrooms      int,
    sqft          int,
    city          text,
    state         text,
    changed_at    timestamptz NOT NULL,
    processed_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (listing_id, lsn)
);
CREATE INDEX IF NOT EXISTS speed_events_changed_idx ON speed_events (changed_at DESC);

-- Both paths together: one row per live listing, newest version wins
CREATE OR REPLACE VIEW gold_live_listings AS
SELECT * FROM (
    SELECT DISTINCT ON (listing_id) *
    FROM (
        SELECT *, 'batch' AS layer FROM serving_listings
        UNION ALL
        SELECT *, 'speed' AS layer FROM speed_listings
    ) versions
    ORDER BY listing_id, lsn DESC, layer
) newest
WHERE NOT is_deleted;

-- Historical dataset plus live listings, per state
CREATE OR REPLACE VIEW gold_market_live AS
SELECT
    state,
    SUM(listings)::bigint AS total_listings,
    SUM(price_sum) / SUM(listings) AS avg_price,
    SUM(live)::bigint AS live_listings,
    SUM(live_for_sale)::bigint AS live_for_sale,
    SUM(live_sold)::bigint AS live_sold
FROM (
    SELECT state, listings, price_sum, 0 AS live, 0 AS live_for_sale, 0 AS live_sold
    FROM serving_market_base
    UNION ALL
    SELECT state, COUNT(*), SUM(price), COUNT(*),
           COUNT(*) FILTER (WHERE status = 'for_sale'), COUNT(*) FILTER (WHERE status = 'sold')
    FROM gold_live_listings GROUP BY state
) parts
GROUP BY state;

-- ---------- Measurements for Grafana ----------
CREATE SCHEMA IF NOT EXISTS monitoring;

CREATE TABLE IF NOT EXISTS monitoring.service_checks (
    at           timestamptz NOT NULL DEFAULT now(),
    service      text NOT NULL,
    up           boolean NOT NULL,
    response_ms  double precision
);
CREATE INDEX IF NOT EXISTS service_checks_at_idx ON monitoring.service_checks (at);

CREATE TABLE IF NOT EXISTS monitoring.stream_progress (
    at        timestamptz NOT NULL DEFAULT now(),
    query     text NOT NULL,
    batch_id  bigint NOT NULL,
    rows      bigint NOT NULL,
    batch_ms  bigint NOT NULL,
    behind    bigint
);
CREATE INDEX IF NOT EXISTS stream_progress_at_idx ON monitoring.stream_progress (at);

-- One row per Great Expectations rule and pipeline run
CREATE TABLE IF NOT EXISTS monitoring.quality_checks (
    run_at        timestamptz NOT NULL,
    source_table  text NOT NULL,
    rule          text NOT NULL,
    bad_percent   double precision NOT NULL,
    passed        boolean NOT NULL
);
