"""Builds the Silver layer (Delta Lake): cleaned, typed and deduplicated.

Rows that break a rule in quality.py go to silver/rejected with the reasons.
Run quality.py first: it stops the pipeline when too many rows are bad.
"""
from pyspark.sql import Window
from pyspark.sql import functions as F

import spark_common as lake
from quality import read_bronze, reject_reasons


def split(name, df):
    """(good rows, bad rows with their reasons)"""
    checked = df.withColumn('reasons', reject_reasons(name))
    return checked.where(F.size('reasons') == 0).drop('reasons'), checked.where(F.size('reasons') > 0)


def newest(df, keys, *order):
    ranked = Window.partitionBy(*keys).orderBy(*order)
    return df.withColumn('n', F.row_number().over(ranked)).where('n = 1').drop('n')


def clean_listings(good):
    home = [
        'city', 'state', 'zip_code', 'price',
        F.col('bed').cast('int').alias('bedrooms'),
        F.col('bath').alias('bathrooms'),
        F.col('house_size').alias('sqft'),
        'acre_lot',
        F.col('street').cast('bigint').alias('street'),
        F.col('brokered_by').cast('bigint').alias('broker'),
        'status',
        F.to_date('prev_sold_date', 'yyyy-MM-dd').alias('prev_sold_date'),
    ]
    cleaned = good.select(*home, 'load_id', 'ingested_at')
    return cleaned.dropDuplicates([c for c in cleaned.columns if c not in ('load_id', 'ingested_at')])


def clean_indicators(good):
    # Every load fetches the full history, so keep the latest version of each value
    latest = newest(good, ['series_id', 'date'], F.col('realtime_start').desc(), F.col('ingested_at').desc())
    return latest.select('series_id', F.to_date('date').alias('observation_date'),
                         F.col('value').cast('double').alias('indicator_value'), 'ingested_at')


def clean_changes(good):
    # Deleted listings are kept and marked, so the merge knows about them
    latest = newest(good, ['listing_id'], F.col('lsn').desc(), F.col('offset').desc())
    return latest.select('listing_id', 'status', 'price', 'bedrooms', 'bathrooms', 'sqft', 'city', 'state', 'zip_code',
                         'is_deleted', 'changed_at', 'lsn', 'ingested_at')


LIVE_SCHEMA = ('listing_id string, status string, price double, bedrooms int, bathrooms int, sqft int, city string, '
               'state string, zip_code string, is_deleted boolean, changed_at timestamp, lsn bigint, ingested_at timestamp')
INDICATOR_SCHEMA = 'series_id string, observation_date date, indicator_value double, ingested_at timestamp'

# Bronze table: (Silver table, cleaning function, schema when there is no Bronze data yet)
TABLES = {
    'listings': (lake.SILVER_LISTINGS, clean_listings, None),
    'economic_indicators': (lake.SILVER_INDICATORS, clean_indicators, INDICATOR_SCHEMA),
    'listing_changes': (lake.SILVER_LIVE, clean_changes, LIVE_SCHEMA),
}


def main():
    spark = lake.get_spark('build_silver')
    rejected = None
    for name, (path, clean, empty_schema) in TABLES.items():
        bronze = read_bronze(spark, name)
        if bronze is None:
            if empty_schema is None:
                raise RuntimeError(f'No Bronze {name}. Run the ingestion first.')
            lake.overwrite_delta(spark.createDataFrame([], empty_schema), path)
            print(f'{name}: no Bronze data yet')
            continue
        good, bad = split(name, bronze)
        lake.overwrite_delta(clean(good).coalesce(4), path)
        bad = bad.select(F.lit(name).alias('source_table'), 'reasons',
                         F.to_json(F.struct(*[c for c in bad.columns if c != 'reasons'])).alias('record'), 'ingested_at')
        rejected = bad if rejected is None else rejected.union(bad)
        print(f"{name}: {spark.read.format('delta').load(path).count()} rows in Silver")

    lake.overwrite_delta(rejected.repartition(1), lake.SILVER_REJECTED)
    for row in (spark.read.format('delta').load(lake.SILVER_REJECTED)
                .select('source_table', F.explode('reasons').alias('reason'))
                .groupBy('source_table', 'reason').count().orderBy('source_table', F.desc('count')).collect()):
        print(f"rejected from {row['source_table']}: {row['count']} because {row['reason']}")
    spark.stop()


if __name__ == '__main__':
    main()
