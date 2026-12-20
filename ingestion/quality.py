"""Quality gate at the entrance of the Silver layer.

The rules are written once and used twice:
- Great Expectations checks each Bronze table as a whole and stops the pipeline
  when too many rows break a rule (python quality.py)
- silver.py moves the few rows that still break one to silver/rejected
"""
import sys
from dataclasses import dataclass

from pyspark.sql import functions as F

import serving
import spark_common as lake


@dataclass
class Rule:
    column: str
    required: bool = False
    min: float | None = None
    max: float | None = None
    values: tuple | None = None
    pattern: str | None = None

    def checks(self):
        """[(reason, GX expectation class name, its arguments, Spark condition for a bad row)]"""
        c = F.col(self.column)
        found = []
        if self.required:
            found.append((f'{self.column} is missing', 'ExpectColumnValuesToNotBeNull', {}, c.isNull()))
        # Below, a missing value is never a problem, in Great Expectations and in Spark
        if self.min is not None or self.max is not None:
            bad = F.lit(False)
            if self.min is not None:
                bad = bad | (c < self.min)
            if self.max is not None:
                bad = bad | (c > self.max)
            found.append((f'{self.column} is out of range', 'ExpectColumnValuesToBeBetween',
                          {'min_value': self.min, 'max_value': self.max}, bad))
        if self.values:
            found.append((f'{self.column} is not a known value', 'ExpectColumnValuesToBeInSet',
                          {'value_set': list(self.values)}, ~c.isin(*self.values)))
        if self.pattern:
            found.append((f'{self.column} has the wrong format', 'ExpectColumnValuesToMatchRegex',
                          {'regex': self.pattern}, ~c.rlike(self.pattern)))
        return found


# Limits only exclude impossible values. gold_homes.sql applies stricter ones for the price model.
RULES = {
    'listings': [
        Rule('price', required=True, min=1, max=1_000_000_000),
        Rule('state', required=True),
        Rule('status', required=True, values=('for_sale', 'sold', 'ready_to_build')),
        Rule('zip_code', pattern=r'^\d{5}$'),
        Rule('bed', min=0, max=100),
        Rule('bath', min=0, max=100),
        Rule('house_size', min=1, max=1_000_000),
        Rule('acre_lot', min=0),
    ],
    # FRED writes "." when it has no value for a date
    'economic_indicators': [
        Rule('series_id', required=True),
        Rule('date', required=True, pattern=r'^\d{4}-\d{2}-\d{2}$'),
        Rule('value', required=True, pattern=r'^-?\d+(\.\d+)?$'),
    ],
    'listing_changes': [
        Rule('listing_id', required=True),
        Rule('lsn', required=True),
        Rule('price', required=True, min=1, max=1_000_000_000),
        Rule('status', required=True, values=('for_sale', 'sold')),
    ],
}
# Share of rows that must pass each rule. FRED has about 4% of dates without a value, and
# change events are few, so one bad row weighs more.
MIN_VALID_SHARE = {'listings': 0.99, 'economic_indicators': 0.9, 'listing_changes': 0.9}


def reject_reasons(name):
    """Spark column: the list of rules a row breaks, empty for a good row."""
    reasons = [F.when(bad, F.lit(reason)) for rule in RULES[name] for reason, _, _, bad in rule.checks()]
    return F.array_compact(F.array(*reasons))


def read_bronze(spark, name):
    """The Bronze rows the next Silver build will use, or None when nothing has been stored yet."""
    path = {'listings': lake.BRONZE_LISTINGS, 'economic_indicators': lake.BRONZE_INDICATORS,
            'listing_changes': lake.BRONZE_CHANGES}[name]
    if not lake.delta_exists(spark, path):
        return None
    df = spark.read.format('delta').load(path)
    if name == 'listings':
        # Every load is a full snapshot of the CSV, so only the latest one counts
        latest = df.agg(F.max('load_id')).first()[0]
        df = df.where(F.col('load_id') == latest)
    return df


def validate(context, name, df):
    """(did every rule pass, one row per rule for Grafana)"""
    import great_expectations as gx
    import great_expectations.expectations as gxe

    suite = context.suites.add(gx.ExpectationSuite(name=name))
    for rule in RULES[name]:
        for _, expectation, arguments, _ in rule.checks():
            suite.add_expectation(getattr(gxe, expectation)(
                column=rule.column, mostly=MIN_VALID_SHARE[name], **arguments))
    batch = (context.data_sources.add_spark(name).add_dataframe_asset(name)
             .add_batch_definition_whole_dataframe('bronze').get_batch({'dataframe': df}))
    result = batch.validate(suite)
    rows = []
    for r in result.results:
        share = r.result.get('unexpected_percent')
        check = r.expectation_config.type.replace('expect_column_values_to_', '').replace('_', ' ')
        rows.append((name, f"{r.expectation_config.kwargs['column']}: {check}", share or 0.0, bool(r.success)))
        print(f"  {'ok  ' if r.success else 'FAIL'} {name}.{r.expectation_config.kwargs['column']}: "
              f"{r.expectation_config.type} ({share or 0:.3f}% bad)")
        if r.exception_info and r.exception_info.get('raised_exception'):
            print(f"       {r.exception_info.get('exception_message')}")
    return result.success, rows


def save_results(rows):
    conn = serving.connect()
    try:
        with conn, conn.cursor() as cur:
            serving.create_tables(cur)
            # now() is the same for the whole transaction, so it identifies this run
            cur.executemany('INSERT INTO monitoring.quality_checks VALUES (now(), %s, %s, %s, %s)', rows)
    finally:
        conn.close()


def main():
    import great_expectations as gx

    spark = lake.get_spark('bronze_quality')
    context = gx.get_context(mode='ephemeral')
    passed, measured = True, []
    for name in RULES:
        df = read_bronze(spark, name)
        rows = 0 if df is None else df.count()
        print(f'{name}: {rows} Bronze rows')
        if rows == 0:
            # There may be no live changes or no FRED key, but there is always a dataset
            passed = passed and name != 'listings'
            continue
        table_passed, results = validate(context, name, df)
        passed = passed and table_passed
        measured += results
    spark.stop()
    save_results(measured)
    print('Bronze data may enter Silver.' if passed else 'Bronze data FAILED validation. Silver was not changed.')
    sys.exit(0 if passed else 1)


if __name__ == '__main__':
    main()
