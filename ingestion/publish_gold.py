"""Stores the Gold tables built by dbt in the lakehouse (Delta Lake).

dbt computes them with DuckDB and copies them to Postgres, which serves the web
app. The Delta tables keep every daily version, so past results can be queried.
"""
import os
import tempfile

import duckdb

import spark_common as lake

DUCKDB_PATH = os.getenv('DBT_DUCKDB_PATH', '/opt/airflow/dbt/housing_dbt/housing.duckdb')


def main():
    with tempfile.TemporaryDirectory() as folder:
        db = duckdb.connect(DUCKDB_PATH, read_only=True)
        tables = [name for (name,) in db.execute(
            """SELECT table_name FROM information_schema.tables
               WHERE table_schema = 'main' AND table_type = 'BASE TABLE' ORDER BY 1""").fetchall()]
        counts = {}
        for name in tables:
            counts[name] = db.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0]
            db.execute(f"""COPY "{name}" TO '{folder}/{name}.parquet' (FORMAT parquet)""")
        db.close()

        spark = lake.get_spark('publish_gold')
        for name in tables:
            path = f'{lake.GOLD}/{name}'
            lake.overwrite_delta(spark.read.parquet(f'file://{folder}/{name}.parquet').coalesce(2), path)
            written = spark.read.format('delta').load(path).count()
            if written != counts[name]:
                raise RuntimeError(f'{name}: {written} rows stored, {counts[name]} expected')
            print(f'{path}: {written} rows')
        spark.stop()


if __name__ == '__main__':
    main()
