"""Run with: docker compose exec airflow-scheduler python -m unittest discover -s /opt/airflow/ml/spark/tests"""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from pyspark.sql import SparkSession  # noqa: E402

from features import FEATURES, TEST_FOLD, build_features, location_prices  # noqa: E402

SCHEMA = ('street bigint, city string, state string, zip_code string, bedrooms int, bathrooms double, sqft double, '
          'acre_lot double, price double')


class Features(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = (SparkSession.builder.master('local[2]').config('spark.ui.enabled', 'false')
                     .config('spark.sql.shuffle.partitions', '2').getOrCreate())

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def homes(self, changes=None):
        # sqft identifies each home in the results
        rows = [(i, 'Austin' if i % 2 else 'Dallas', 'Texas', '78704' if i % 2 else '75201', 2, 1.0, 1000.0 + i,
                 None if i % 5 == 0 else 0.2, (changes or {}).get(i, 200000.0 + 1000 * i)) for i in range(120)]
        return self.spark.createDataFrame(rows, SCHEMA)

    def features(self, homes):
        return {round(math.exp(r.log_sqft)) - 1000: r for r in build_features(homes).collect()}

    def test_every_home_gets_complete_features(self):
        rows = self.features(self.homes())
        self.assertEqual(len(rows), 120)
        self.assertTrue(all(r[f] is not None and math.isfinite(r[f]) for r in rows.values() for f in FEATURES))
        self.assertEqual((rows[5].has_lot, rows[5].log_lot, rows[6].has_lot), (0.0, 0.0, 1.0))

    def test_own_price_never_reaches_the_features(self):
        before = self.features(self.homes())
        train = next(i for i, r in before.items() if r.fold != TEST_FOLD)
        test = next(i for i, r in before.items() if r.fold == TEST_FOLD)
        after = self.features(self.homes({train: 9e6, test: 9e6}))
        # Only the state's starting average, shared by every home, may move a little
        self.assertAlmostEqual(after[train].loc_zip, before[train].loc_zip, places=2)
        other = next(i for i, r in before.items()
                     if i % 2 == train % 2 and r.fold not in (TEST_FOLD, before[train].fold))
        self.assertGreater(after[other].loc_zip, before[other].loc_zip + 0.02)

    def test_a_test_price_changes_nothing(self):
        before = self.features(self.homes())
        test = next(i for i, r in before.items() if r.fold == TEST_FOLD)
        after = self.features(self.homes({test: 9e6}))
        for i, row in before.items():
            for f in FEATURES:
                self.assertAlmostEqual(after[i][f], row[f], places=9)

    def test_location_prices_cover_every_level(self):
        rows = location_prices(self.homes()).collect()
        self.assertEqual({r.level for r in rows}, {'state', 'zip3', 'city', 'zip'})
        self.assertIn('texas|austin', {r.key for r in rows})


if __name__ == '__main__':
    unittest.main()
