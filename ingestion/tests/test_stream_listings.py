"""Run with: docker compose exec airflow-scheduler python -m unittest discover -s /opt/airflow/ingestion/tests"""
import json
import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from pyspark.sql import SparkSession  # noqa: E402

from stream_listings import newest_versions, parse_changes  # noqa: E402

HOME = {'id': 'a', 'status': 'for_sale', 'price': 100000.0, 'bedrooms': 2, 'bathrooms': 1, 'sqft': 900,
        'city': 'Austin', 'state': 'Texas', 'zip_code': '00601'}


def change(op, before, after, lsn=1):
    return json.dumps({'op': op, 'before': before, 'after': after, 'source': {'ts_ms': 1700000000000, 'lsn': lsn}})


class ParseChanges(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = (SparkSession.builder.master('local[1]').config('spark.ui.enabled', 'false')
                     .config('spark.sql.shuffle.partitions', '1').getOrCreate())

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def parse(self, *values):
        rows = [(v, 't', 0, i, datetime(2026, 1, 1)) for i, v in enumerate(values)]
        return parse_changes(self.spark.createDataFrame(
            rows, 'value string, topic string, partition int, offset long, timestamp timestamp'))

    def test_names_each_kind_of_change(self):
        sold = {**HOME, 'status': 'sold'}
        rows = self.parse(
            change('r', None, HOME), change('c', None, HOME), change('u', HOME, {**HOME, 'price': 95000.0}),
            change('u', HOME, sold), change('u', sold, sold), change('d', HOME, None),
        ).orderBy('offset').collect()
        self.assertEqual([r.event for r in rows], ['existing', 'new', 'price_change', 'sold', 'other', 'removed'])
        self.assertEqual((rows[2].old_price, rows[2].price), (100000.0, 95000.0))
        self.assertEqual([r.is_deleted for r in rows], [False] * 5 + [True])
        self.assertEqual((rows[5].listing_id, rows[5].zip_code), ('a', '00601'))

    def test_unreadable_message_is_kept_for_bronze(self):
        rows = self.parse('not json', None).collect()
        self.assertEqual([r.listing_id for r in rows], [None, None])
        self.assertEqual(rows[0].raw, 'not json')

    def test_newest_version_wins_whatever_the_arrival_order(self):
        rows = newest_versions(self.parse(
            change('u', HOME, {**HOME, 'price': 3.0}, lsn=30), change('c', None, HOME, lsn=10),
            change('c', None, {**HOME, 'id': 'b'}, lsn=20))).collect()
        self.assertEqual({r.listing_id: (r.price, r.lsn) for r in rows}, {'a': (3.0, 30), 'b': (100000.0, 20)})


if __name__ == '__main__':
    unittest.main()
