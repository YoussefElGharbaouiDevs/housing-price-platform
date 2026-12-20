"""Prints what is in the lakehouse: every Delta table, its rows and its versions.

docker compose exec airflow-scheduler python /opt/airflow/ingestion/show_lakehouse.py
Add a layer and table to see its history: ... show_lakehouse.py gold/gold_market_overview
"""
import sys

import spark_common as lake


def main():
    spark = lake.get_spark('show_lakehouse')
    if len(sys.argv) > 1:
        path = f's3a://{sys.argv[1]}'
        spark.sql(f'DESCRIBE HISTORY delta.`{path}`').selectExpr(
            'version', "date_format(timestamp, 'yyyy-MM-dd HH:mm:ss') AS written_at", 'operation',
            "operationMetrics['numOutputRows'] AS rows_written").show(20, truncate=False)
    else:
        print(f"\n{'table':<36}{'rows':>12}{'versions':>10}")
        for layer in ('bronze', 'silver', 'gold'):
            for path in lake.delta_tables(spark, f's3a://{layer}'):
                rows = spark.read.format('delta').load(path).count()
                versions = spark.sql(f'DESCRIBE HISTORY delta.`{path}`').count()
                print(f"{path.replace('s3a://', ''):<36}{rows:>12,}{versions:>10}")
    spark.stop()


if __name__ == '__main__':
    main()
