import json
import os
from datetime import datetime, timezone

from kafka import KafkaConsumer, TopicPartition
from kafka.structs import OffsetAndMetadata
from pyspark.sql import functions as F

from spark_common import FRED_SCHEMA, LISTING_SCHEMA, TOPIC_NAME, get_spark

GROUP_ID = 'housing_consumer_group_v2'


def get_offset_ranges(consumer):
    """Return {TopicPartition: (start, end)} for everything not yet committed by the group."""
    partitions = [TopicPartition(TOPIC_NAME, p) for p in consumer.partitions_for_topic(TOPIC_NAME) or []]
    beginning = consumer.beginning_offsets(partitions) if partitions else {}
    end = consumer.end_offsets(partitions) if partitions else {}
    ranges = {}
    for tp in partitions:
        start = consumer.committed(tp)
        # No commit yet, or the commit no longer matches the topic (expired or recreated)
        if start is None or not beginning[tp] <= start <= end[tp]:
            start = beginning[tp]
        ranges[tp] = (start, end[tp])
    return ranges


def offsets_json(ranges, index):
    return json.dumps({TOPIC_NAME: {str(tp.partition): r[index] for tp, r in ranges.items()}})


def parse_messages(messages):
    """Split raw JSON messages into (listings, api observations)."""
    raw = messages.select(F.col('value').cast('string').alias('json'))
    envelope = raw.select(
        'json',
        F.from_json('json', 'source STRING, series_id STRING, load_id STRING, payload STRING').alias('m'),
    ).select('json', 'm.*')

    api = (
        envelope.where(F.col('source') == 'api')
        .select(F.from_json('payload', FRED_SCHEMA).alias('p'), 'series_id')
        .select('p.*', 'series_id')
    )

    # Messages without a source wrapper are bare listing records, with no load_id
    fallback_load_id = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')
    listing_json = F.when(F.col('source') == 'dataset', F.col('payload')).otherwise(F.col('json'))
    listings = (
        envelope.where(F.coalesce(F.col('source'), F.lit('')) != 'api')
        .select(F.from_json(listing_json, LISTING_SCHEMA).alias('p'),
                F.coalesce('load_id', F.lit(fallback_load_id)).alias('load_id'))
        .select('p.*', 'load_id')
        .dropna(how='all', subset=LISTING_SCHEMA.names)  # malformed JSON parses to an all-null row
    )
    return listings, api


def main():
    kafka_broker = os.getenv('KAFKA_BOOTSTRAP_SERVERS', 'kafka:29092')

    # Spark's batch Kafka reader does not track consumer groups, so the group's
    # offsets are read here and committed only after the write has succeeded.
    print(f"Connecting to Kafka broker at {kafka_broker}")
    consumer = KafkaConsumer(bootstrap_servers=[kafka_broker], group_id=GROUP_ID, enable_auto_commit=False)
    ranges = get_offset_ranges(consumer)
    total = sum(end - start for start, end in ranges.values())
    print(f"Found {total} new messages.")
    if total == 0:
        consumer.close()
        return

    spark = get_spark('housing_consumer')
    messages = (
        spark.read.format('kafka')
        .option('kafka.bootstrap.servers', kafka_broker)
        .option('subscribe', TOPIC_NAME)
        .option('startingOffsets', offsets_json(ranges, 0))
        .option('endingOffsets', offsets_json(ranges, 1))
        .load()
    )

    listings, api = parse_messages(messages)
    if listings.isEmpty():
        print("No dataset records to write.")
    else:
        # One folder per load. Only the folders present in this batch are replaced,
        # so a retry after a failed commit does not duplicate rows.
        (listings.write
            .mode('overwrite')
            .option('partitionOverwriteMode', 'dynamic')
            .partitionBy('load_id')
            .parquet('s3a://bronze/dataset'))
        print("Wrote dataset records to s3a://bronze/dataset")

    if api.isEmpty():
        print("No API records to write.")
    else:
        api.write.mode('append').parquet('s3a://bronze/api')
        print("Wrote API records to s3a://bronze/api")

    spark.stop()
    consumer.commit({tp: OffsetAndMetadata(end, '') for tp, (_, end) in ranges.items()})
    consumer.close()


if __name__ == "__main__":
    main()
