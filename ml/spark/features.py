"""Features for the Spark MLlib price models, built from the Gold table of homes."""
from functools import reduce

from pyspark.sql import Window
from pyspark.sql import functions as F

# Broad to narrow. Each level is smoothed towards the one before it, so a zip
# code with few homes falls back to its city, then its area, then its state.
LEVELS = ['state', 'zip3', 'city', 'zip']
SMOOTHING = 15
FOLDS = 6        # location averages never use the prices of a home's own fold
TEST_FOLD = -1
FEATURES = ['bedrooms', 'bathrooms', 'log_sqft', 'log_lot', 'has_lot'] + [f'loc_{level}' for level in LEVELS]


def assign_folds(homes):
    """10% of the homes are kept for the final test. Units in one building stay together."""
    group = F.xxhash64('street', 'zip_code')
    return homes.withColumn(
        'fold', F.when(F.pmod(group, F.lit(10)) == 0, F.lit(TEST_FOLD))
        .otherwise(F.pmod(F.floor(group / 10), F.lit(FOLDS))).cast('int'))


def with_keys(homes):
    state, city = F.lower(F.trim('state')), F.lower(F.trim('city'))
    return (
        homes
        .withColumn('key_state', state)
        .withColumn('key_zip3', F.substring('zip_code', 1, 3))
        .withColumn('key_city', F.concat_ws('|', state, city))
        .withColumn('key_zip', F.col('zip_code'))
        .withColumn('log_price', F.log('price'))
        .withColumn('log_ppsf', F.log(F.col('price') / F.col('sqft')))
    )


def build_features(homes):
    """One row per home with FEATURES, log_price, price and fold (TEST_FOLD for the test homes).

    loc_* is the usual log price per sqft around the home. It is a price, so it must
    not contain the home's own: training homes use the other folds, and test homes
    use the training homes only.
    """
    rows = with_keys(assign_folds(homes))
    training = rows.where(F.col('fold') != TEST_FOLD)
    value = F.lit(training.agg(F.avg('log_ppsf')).first()[0])

    for level in LEVELS:
        key = f'key_{level}'
        per_fold = training.groupBy(key, 'fold').agg(F.sum('log_ppsf').alias('fold_sum'), F.count('*').alias('fold_count'))
        everywhere = Window.partitionBy(key)
        per_fold = (per_fold.withColumn('total_sum', F.sum('fold_sum').over(everywhere))
                    .withColumn('total_count', F.sum('fold_count').over(everywhere)).cache())
        totals = per_fold.select(key, 'total_sum', 'total_count').distinct()
        own = per_fold.select(key, 'fold', 'fold_sum', 'fold_count')
        rows = rows.join(F.broadcast(totals), key, 'left').join(F.broadcast(own), [key, 'fold'], 'left')
        known_sum = F.coalesce('total_sum', F.lit(0.0)) - F.coalesce('fold_sum', F.lit(0.0))
        known_count = F.coalesce('total_count', F.lit(0)) - F.coalesce('fold_count', F.lit(0))
        rows = (rows.withColumn(f'loc_{level}', (known_sum + SMOOTHING * value) / (known_count + SMOOTHING))
                .drop('total_sum', 'total_count', 'fold_sum', 'fold_count'))
        value = F.col(f'loc_{level}')

    return rows.select(
        F.col('bedrooms').cast('double').alias('bedrooms'),
        F.col('bathrooms').cast('double').alias('bathrooms'),
        F.log('sqft').alias('log_sqft'),
        F.log1p(F.coalesce('acre_lot', F.lit(0.0))).alias('log_lot'),
        F.col('acre_lot').isNotNull().cast('double').alias('has_lot'),
        *[f'loc_{level}' for level in LEVELS],
        'price', 'log_price', 'fold',
    )


def location_prices(homes):
    """Average log price per sqft for every place, needed to price a home that is not in the data."""
    training = with_keys(assign_folds(homes)).where(F.col('fold') != TEST_FOLD)
    return reduce(lambda a, b: a.union(b), [
        training.groupBy(F.col(f'key_{level}').alias('key'))
        .agg(F.avg('log_ppsf').alias('log_ppsf'), F.count('*').alias('homes'))
        .select(F.lit(level).alias('level'), 'key', 'log_ppsf', 'homes')
        for level in LEVELS])
