"""Analytical cube of the housing market, computed with Spark SQL from Silver.

GROUP BY CUBE gives one row for every combination of the five dimensions, and for
every total: 'All' means that a dimension was summed up. Any slice is then a simple
lookup, which the Explore page of the web app does in Postgres.
"""
import io

import serving
import spark_common as lake

DIMENSIONS = ['state', 'status', 'price_band', 'bedrooms', 'size_band']
CUBE_TABLE = f'{lake.GOLD}/gold_market_cube'

LABELLED = """
SELECT
    state,
    CASE status WHEN 'for_sale' THEN 'For sale' WHEN 'sold' THEN 'Sold' ELSE 'Ready to build' END AS status,
    CASE WHEN price < 100000 THEN 'Under $100K' WHEN price < 250000 THEN '$100K-$250K'
         WHEN price < 500000 THEN '$250K-$500K' WHEN price < 750000 THEN '$500K-$750K'
         WHEN price < 1000000 THEN '$750K-$1M' ELSE '$1M and over' END AS price_band,
    CASE WHEN bedrooms >= 5 THEN '5 or more' WHEN bedrooms = 1 THEN '1 bedroom'
         WHEN bedrooms >= 2 THEN concat(bedrooms, ' bedrooms') ELSE 'Not given' END AS bedrooms,
    CASE WHEN sqft IS NULL THEN 'Not given' WHEN sqft < 1000 THEN 'Under 1,000 sqft'
         WHEN sqft < 1500 THEN '1,000-1,499 sqft' WHEN sqft < 2000 THEN '1,500-1,999 sqft'
         WHEN sqft < 3000 THEN '2,000-2,999 sqft' ELSE '3,000 sqft and over' END AS size_band,
    price,
    price / sqft AS price_per_sqft
FROM silver_listings
"""

# Counting equal prices first keeps this small. The median is then the price where the
# running total of listings passes half: exact, and Spark can do it without much memory.
CUBE = f"""
WITH counted AS (
    SELECT {', '.join(DIMENSIONS)}, price, count(*) AS listings,
           sum(price_per_sqft) AS ppsf_sum, count(price_per_sqft) AS ppsf_count
    FROM labelled
    GROUP BY {', '.join(DIMENSIONS)}, price
), cells AS (
    SELECT {', '.join(f"coalesce({d}, 'All') AS {d}" for d in DIMENSIONS)}, price,
           sum(listings) AS listings, sum(ppsf_sum) AS ppsf_sum, sum(ppsf_count) AS ppsf_count
    FROM counted
    GROUP BY price, CUBE ({', '.join(DIMENSIONS)})
), ranked AS (
    SELECT *, sum(listings) OVER (PARTITION BY {', '.join(DIMENSIONS)} ORDER BY price) AS running,
           sum(listings) OVER (PARTITION BY {', '.join(DIMENSIONS)}) AS total
    FROM cells
)
SELECT
    {', '.join(DIMENSIONS)},
    sum(listings) AS listings,
    round(sum(price * listings) / sum(listings)) AS avg_price,
    (min(price) FILTER (WHERE running * 2 >= total) + min(price) FILTER (WHERE running * 2 > total)) / 2 AS median_price,
    round(sum(ppsf_sum) / sum(ppsf_count), 2) AS avg_price_per_sqft
FROM ranked
GROUP BY {', '.join(DIMENSIONS)}
"""


def build_cube(spark, listings):
    listings.createOrReplaceTempView('silver_listings')
    spark.sql(LABELLED).createOrReplaceTempView('labelled')
    return spark.sql(CUBE)


def copy_to_warehouse(cube):
    """Swap the table in one transaction, so the web app never finds it missing."""
    text = io.StringIO()
    frame = cube.toPandas()
    frame.to_csv(text, index=False, header=False)
    text.seek(0)
    conn = serving.connect()
    try:
        with conn, conn.cursor() as cur:
            cur.execute('DROP TABLE IF EXISTS gold_market_cube')
            cur.execute(f"""CREATE TABLE gold_market_cube (
                {', '.join(f'{d} text NOT NULL' for d in DIMENSIONS)},
                listings bigint NOT NULL, avg_price double precision, median_price double precision,
                avg_price_per_sqft double precision, PRIMARY KEY ({', '.join(DIMENSIONS)}))""")
            cur.copy_expert(f"COPY gold_market_cube ({', '.join(frame.columns)}) FROM STDIN WITH CSV", text)
    finally:
        conn.close()
    return len(frame)


def main():
    spark = lake.get_spark('build_cube')
    listings = spark.read.format('delta').load(lake.SILVER_LISTINGS)
    lake.overwrite_delta(build_cube(spark, listings).repartition(1), CUBE_TABLE)
    cube = spark.read.format('delta').load(CUBE_TABLE)
    grand_total = cube.where(' AND '.join(f"{d} = 'All'" for d in DIMENSIONS)).first()['listings']
    if grand_total != listings.count():
        raise RuntimeError(f'The cube counts {grand_total} listings, Silver has {listings.count()}')
    print(f'Cube: {copy_to_warehouse(cube)} cells for {grand_total} listings')
    spark.stop()


if __name__ == '__main__':
    main()
