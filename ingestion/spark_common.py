import os

from pyspark.sql import SparkSession
from pyspark.sql.types import DoubleType, StringType, StructField, StructType

TOPIC_NAME = 'housing_raw'

# Lakehouse tables (Delta Lake on MinIO)
BRONZE_LISTINGS = 's3a://bronze/listings'
BRONZE_INDICATORS = 's3a://bronze/economic_indicators'
BRONZE_CHANGES = 's3a://bronze/listing_changes'
SILVER_LISTINGS = 's3a://silver/listings'
SILVER_INDICATORS = 's3a://silver/economic_indicators'
SILVER_LIVE = 's3a://silver/live_listings'
SILVER_REJECTED = 's3a://silver/rejected'
GOLD = 's3a://gold'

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



def with_corrupt_record(schema):
    return StructType([*schema.fields, StructField('corrupt_record', StringType())])


def get_spark(app_name):
    """Local-mode session. The Kafka, S3A and Delta jars are baked into the Airflow image."""
    minio_endpoint = os.getenv('MINIO_ENDPOINT', 'minio:9000')
    spark = (
        SparkSession.builder
        .appName(app_name)
        .master(os.getenv('SPARK_MASTER', 'local[4]'))
        .config('spark.driver.memory', os.getenv('SPARK_DRIVER_MEMORY', '1g'))
        .config('spark.ui.enabled', 'false')
        .config('spark.hadoop.fs.s3a.endpoint', f'http://{minio_endpoint}')
        .config('spark.hadoop.fs.s3a.access.key', os.environ['MINIO_ACCESS_KEY'])
        .config('spark.hadoop.fs.s3a.secret.key', os.environ['MINIO_SECRET_KEY'])
        .config('spark.hadoop.fs.s3a.aws.credentials.provider',
                'org.apache.hadoop.fs.s3a.SimpleAWSCredentialsProvider')
        .config('spark.hadoop.fs.s3a.path.style.access', 'true')
        .config('spark.hadoop.fs.s3a.connection.ssl.enabled', 'false')
        .config('spark.sql.extensions', 'io.delta.sql.DeltaSparkSessionExtension')
        .config('spark.sql.catalog.spark_catalog', 'org.apache.spark.sql.delta.catalog.DeltaCatalog')
        # One small machine: the defaults of 200, 10,000 and 50 only add overhead
        .config('spark.sql.sources.parallelPartitionDiscovery.parallelism', '8')
        .config('spark.sql.shuffle.partitions', '16')
        .config('spark.databricks.delta.snapshotPartitions', '2')
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel('WARN')
    return spark


def _list(spark, path):
    jvm = spark._jvm
    hadoop_path = jvm.org.apache.hadoop.fs.Path(path)
    fs = hadoop_path.getFileSystem(spark._jsc.hadoopConfiguration())
    return [s.getPath().getName() for s in fs.listStatus(hadoop_path)] if fs.exists(hadoop_path) else []


def delta_exists(spark, path):
    return '_delta_log' in _list(spark, path)


def delta_tables(spark, bucket):
    return [f'{bucket}/{name}' for name in sorted(_list(spark, bucket + '/')) if delta_exists(spark, f'{bucket}/{name}')]


def overwrite_delta(df, path):
    """Replace a table in one step: readers see the old version until the new one is complete."""
    df.write.format('delta').mode('overwrite').option('overwriteSchema', 'true').save(path)
    # Remove files of versions older than the 7 days Delta keeps by default
    df.sparkSession.sql(f'VACUUM delta.`{path}`')
