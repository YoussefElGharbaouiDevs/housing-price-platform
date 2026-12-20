import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from pyspark.sql import SparkSession  # noqa: E402

from build_cube import DIMENSIONS, build_cube  # noqa: E402


class Cube(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = (SparkSession.builder.master('local[1]').config('spark.ui.enabled', 'false')
                     .config('spark.sql.shuffle.partitions', '1').getOrCreate())
        rows = [('Texas', 'for_sale', 200000.0, 2, 1000.0), ('Texas', 'sold', 400000.0, 3, 2000.0),
                ('Ohio', 'for_sale', 90000.0, None, None)]
        listings = cls.spark.createDataFrame(rows, 'state string, status string, price double, bedrooms int, sqft double')
        cls.cells = {tuple(r[d] for d in DIMENSIONS): r for r in build_cube(cls.spark, listings).collect()}

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def test_totals(self):
        everything = self.cells['All', 'All', 'All', 'All', 'All']
        self.assertEqual((everything.listings, everything.avg_price), (3, 230000))
        self.assertEqual(self.cells['Texas', 'All', 'All', 'All', 'All'].median_price, 300000)

    def test_one_cell_of_every_dimension(self):
        cell = self.cells['Texas', 'For sale', '$100K-$250K', '2 bedrooms', '1,000-1,499 sqft']
        self.assertEqual((cell.listings, cell.avg_price_per_sqft), (1, 200))

    def test_missing_details_are_not_mistaken_for_totals(self):
        land = self.cells['Ohio', 'All', 'All', 'Not given', 'Not given']
        self.assertEqual((land.listings, land.avg_price_per_sqft), (1, None))


if __name__ == '__main__':
    unittest.main()
