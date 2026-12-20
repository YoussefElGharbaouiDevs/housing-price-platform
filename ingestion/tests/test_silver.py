import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from pyspark.sql import SparkSession  # noqa: E402
from pyspark.sql import functions as F  # noqa: E402

from consumer import parse_messages  # noqa: E402
from silver import clean_changes, clean_indicators, clean_listings, split  # noqa: E402
from spark_common import LISTING_SCHEMA  # noqa: E402

NOW = datetime(2026, 1, 1)
HOME = {'brokered_by': 1.0, 'status': 'for_sale', 'price': 100000.0, 'bed': 3.0, 'bath': 2.0, 'acre_lot': 0.1,
        'street': 5.0, 'city': 'Adjuntas', 'state': 'Puerto Rico', 'zip_code': '00601', 'house_size': 900.0,
        'prev_sold_date': '2020-01-31'}


class Silver(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = (SparkSession.builder.master('local[1]').config('spark.ui.enabled', 'false')
                     .config('spark.sql.shuffle.partitions', '1').getOrCreate())

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def listings(self, *changes):
        rows = [tuple({**HOME, **c}[n] for n in LISTING_SCHEMA.names) for c in changes]
        return (self.spark.createDataFrame(rows, LISTING_SCHEMA)
                .withColumn('load_id', F.lit('1')).withColumn('ingested_at', F.lit(NOW)))

    def test_bad_listings_are_rejected_with_every_reason(self):
        good, bad = split('listings', self.listings(
            {}, {'price': None}, {'price': 0.0, 'state': None}, {'price': 2147483600.0}, {'zip_code': '601'},
            {'status': 'unknown'}, {'house_size': 1e9}))
        self.assertEqual(good.count(), 1)
        self.assertEqual([r.reasons for r in bad.collect()], [
            ['price is missing'], ['price is out of range', 'state is missing'], ['price is out of range'],
            ['zip_code has the wrong format'], ['status is not a known value'], ['house_size is out of range']])

    def test_unknown_details_are_allowed(self):
        good, _ = split('listings', self.listings(
            {'bed': None, 'bath': None, 'house_size': None, 'zip_code': None, 'city': None, 'acre_lot': None}))
        self.assertEqual(good.count(), 1)

    def test_listings_are_typed_and_deduplicated(self):
        rows = clean_listings(self.listings({}, {}, {'price': 5.0})).orderBy(F.desc('price')).collect()
        self.assertEqual(len(rows), 2)
        self.assertEqual((rows[0].bedrooms, rows[0].sqft, rows[0].zip_code, str(rows[0].prev_sold_date)),
                         (3, 900.0, '00601', '2020-01-31'))

    def test_indicators_keep_the_latest_revision(self):
        df = self.spark.createDataFrame(
            [('2026-01-01', '2020-01-01', '3.5', 'RATE', NOW), ('2026-02-01', '2020-01-01', '3.6', 'RATE', NOW),
             ('2026-02-01', '2020-01-08', '.', 'RATE', NOW)],
            'realtime_start string, date string, value string, series_id string, ingested_at timestamp')
        good, bad = split('economic_indicators', df)
        self.assertEqual([r.indicator_value for r in clean_indicators(good).collect()], [3.6])
        self.assertEqual(bad.first().reasons, ['value has the wrong format'])

    def test_deleted_live_listing_stays_marked(self):
        schema = ('listing_id string, status string, price double, bedrooms int, bathrooms int, sqft int, city string, '
                  'state string, zip_code string, is_deleted boolean, changed_at timestamp, lsn bigint, offset bigint, '
                  'ingested_at timestamp')
        row = ('a', 'sold', 1.0, 1, 1, 1, 'c', 's', '1')
        rows = clean_changes(self.spark.createDataFrame(
            [(*row, True, NOW, 20, 1, NOW), (*row, False, NOW, 10, 0, NOW)], schema)).collect()
        self.assertEqual([(r.lsn, r.is_deleted) for r in rows], [(20, True)])

    def test_bronze_keeps_messages_it_cannot_read(self):
        values = ['{"source":"dataset","load_id":"7","payload":{"price":5.0,"zip_code":"00601"}}',
                  'not json', '{"source":"dataset","load_id":"7","payload":{"price":"abc"}}',
                  '{"source":"api","series_id":"RATE","payload":{"date":"2020-01-01","value":"3.5"}}']
        listings, api = parse_messages(self.spark.createDataFrame(
            [(v, 't', 0, i, NOW) for i, v in enumerate(values)],
            'value string, topic string, partition int, offset long, timestamp timestamp'))
        rows = listings.orderBy('offset').collect()
        self.assertEqual([r.corrupt_record for r in rows], [None, 'not json', '{"price":"abc"}'])
        self.assertEqual((rows[0].zip_code, rows[0].load_id, rows[0].offset), ('00601', '7', 0))
        self.assertEqual([(r.series_id, r.value, r.corrupt_record) for r in api.collect()], [('RATE', '3.5', None)])


if __name__ == '__main__':
    unittest.main()
