import os
from datetime import datetime, timezone

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from pyspark.sql import functions as F

from spark_common import FRED_SCHEMA, LISTING_SCHEMA, TOPIC_NAME, get_spark


def fetch_fred_data(series_id, api_key):
    url = f"https://api.stlouisfed.org/fred/series/observations?series_id={series_id}&api_key={api_key}&file_type=json"
    # Name lookups from inside Docker sometimes fail for a moment, so try again for up to a minute or so
    with requests.Session() as session:
        session.mount('https://', HTTPAdapter(max_retries=Retry(total=7, backoff_factor=0.5)))
        response = session.get(url, timeout=30)
    if response.status_code == 200:
        data = response.json()
        return data.get('observations', [])
    else:
        print(f"Error fetching {series_id}: {response.text}")
        return []


def send_to_kafka(df, kafka_broker):
    (df.write
        .format('kafka')
        .option('kafka.bootstrap.servers', kafka_broker)
        .option('topic', TOPIC_NAME)
        .save())


def main():
    kafka_broker = os.getenv('KAFKA_BOOTSTRAP_SERVERS', 'kafka:29092')
    data_path = os.getenv('HOUSING_DATA_PATH', '/opt/airflow/data/realtor-data.csv')
    fred_api_key = os.getenv('FRED_API_KEY')

    spark = get_spark('housing_producer')

    # 1. Fetch from FRED API
    if fred_api_key:
        for series_id in ['MORTGAGE30US', 'CSUSHPINSA']:
            print(f"Fetching {series_id} from FRED API...")
            observations = fetch_fred_data(series_id, fred_api_key)
            if observations:
                rows = [tuple(obs.get(name) for name in FRED_SCHEMA.names) for obs in observations]
                messages = spark.createDataFrame(rows, FRED_SCHEMA).select(
                    F.to_json(F.struct(
                        F.lit('api').alias('source'),
                        F.lit(series_id).alias('series_id'),
                        F.struct(*FRED_SCHEMA.names).alias('payload'),
                    )).alias('value')
                )
                send_to_kafka(messages, kafka_broker)
            print(f"Sent {len(observations)} records for {series_id}")
    else:
        print("FRED_API_KEY not set. Skipping FRED API ingestion.")

    # 2. Read Dataset
    if not os.path.exists(data_path):
        print(f"Data file not found at {data_path}.")
        spark.stop()
        return

    print(f"Sending dataset {data_path} to Kafka topic '{TOPIC_NAME}'")
    listings = spark.read.csv(f'file://{data_path}', header=True, schema=LISTING_SCHEMA)
    # Identifies this full snapshot of the CSV, so dbt can read only the latest one
    load_id = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')
    # to_json omits null fields, so missing values never reach the message
    messages = listings.select(
        F.to_json(F.struct(
            F.lit('dataset').alias('source'),
            F.lit(load_id).alias('load_id'),
            F.struct(*LISTING_SCHEMA.names).alias('payload'),
        )).alias('value')
    )
    send_to_kafka(messages, kafka_broker)
    print("Finished sending dataset records to Kafka.")
    spark.stop()


if __name__ == "__main__":
    main()
