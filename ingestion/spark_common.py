import os

from pyspark.sql import SparkSession
from pyspark.sql.types import DoubleType, StringType, StructField, StructType

TOPIC_NAME = 'housing_raw'

# Explicit schema: avoids an extra inference pass over the CSV and keeps
# zip codes as text so leading zeros survive ("00601").
LISTING_SCHEMA = StructType([
    StructField('brokered_by', DoubleType()),
    StructField('status', StringType()),
    StructField('price', DoubleType()),
    StructField('bed', DoubleType()),
    StructField('bath', DoubleType()),
    StructField('acre_lot', DoubleType()),
    StructField('street', DoubleType()),
    StructField('city', StringType()),
    StructField('state', StringType()),
    StructField('zip_code', StringType()),
    StructField('house_size', DoubleType()),
    StructField('prev_sold_date', StringType()),
])

FRED_SCHEMA = StructType([
    StructField('realtime_start', StringType()),
    StructField('realtime_end', StringType()),
    StructField('date', StringType()),
    StructField('value', StringType()),
])


def get_spark(app_name):
    """Local-mode session. The Kafka and S3A jars are baked into the Airflow image."""
    minio_endpoint = os.getenv('MINIO_ENDPOINT', 'minio:9000')
    spark = (
        SparkSession.builder
        .appName(app_name)
        .master(os.getenv('SPARK_MASTER', 'local[4]'))
        .config('spark.driver.memory', os.getenv('SPARK_DRIVER_MEMORY', '1g'))
        .config('spark.ui.enabled', 'false')
        .config('spark.hadoop.fs.s3a.endpoint', f'http://{minio_endpoint}')
        .config('spark.hadoop.fs.s3a.access.key', os.getenv('MINIO_ACCESS_KEY', 'minioadmin'))
        .config('spark.hadoop.fs.s3a.secret.key', os.getenv('MINIO_SECRET_KEY', 'minioadmin'))
        .config('spark.hadoop.fs.s3a.aws.credentials.provider',
                'org.apache.hadoop.fs.s3a.SimpleAWSCredentialsProvider')
        .config('spark.hadoop.fs.s3a.path.style.access', 'true')
        .config('spark.hadoop.fs.s3a.connection.ssl.enabled', 'false')
        # No _SUCCESS marker next to the parquet files
        .config('spark.hadoop.mapreduce.fileoutputcommitter.marksuccessfuljobs', 'false')
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel('WARN')
    return spark
