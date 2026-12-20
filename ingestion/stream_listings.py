"""Speed path: streams listing changes captured by Debezium.

Two queries read the same Kafka topic:
- speed: every few seconds, updates the newest version of each listing in Postgres
- bronze: every few minutes, adds every change to a Delta table for the batch path

Both can safely receive the same change twice after a restart.
"""
import os

import psycopg2
from kafka.admin import KafkaAdminClient, NewTopic
from kafka.errors import TopicAlreadyExistsError
from psycopg2.extras import execute_values
from pyspark.sql import Window
from pyspark.sql import functions as F

import serving
from spark_common import BRONZE_CHANGES, get_spark

TOPIC = 'live.public.listings'
CHECKPOINTS = os.getenv('CHECKPOINT_DIR', '/opt/airflow/checkpoints')
SPEED_SECONDS = os.getenv('SPEED_TRIGGER_SECONDS', '5')
BRONZE_SECONDS = os.getenv('BRONZE_TRIGGER_SECONDS', '300')

ROW = ('struct<id:string,status:string,price:double,bedrooms:int,bathrooms:int,sqft:int,'
       'city:string,state:string,zip_code:string>')
CHANGE_SCHEMA = f'before {ROW}, after {ROW}, source struct<ts_ms:bigint,lsn:bigint>, op string'
HOME_COLUMNS = ['status', 'price', 'bedrooms', 'bathrooms', 'sqft', 'city', 'state', 'zip_code']
LISTING_COLUMNS = ['listing_id', *HOME_COLUMNS, 'is_deleted', 'changed_at', 'lsn']
EVENT_COLUMNS = ['listing_id', 'lsn', 'event', 'price', 'old_price', 'bedrooms', 'sqft', 'city', 'state', 'changed_at']


def parse_changes(messages):
    """One row per message, with the original text. Both paths use this, so the rules exist once."""
    changes = (
        messages.select(F.col('value').cast('string').alias('raw'), 'topic', 'partition', 'offset',
                        F.col('timestamp').alias('kafka_timestamp'))
        .withColumn('c', F.from_json('raw', CHANGE_SCHEMA))
        .withColumn('home', F.coalesce('c.after', 'c.before'))
    )
    event = (
        F.when(F.col('c.op') == 'r', 'existing')  # already there when Debezium first connected
        .when(F.col('c.op') == 'c', 'new')
        .when(F.col('c.op') == 'd', 'removed')
        .when((F.col('c.after.status') == 'sold') & ~F.col('c.before.status').eqNullSafe('sold'), 'sold')
        .when(F.col('c.after.price') != F.col('c.before.price'), 'price_change')
        .otherwise('other')
    )
    return changes.select(
        F.col('home.id').alias('listing_id'),
        *[f'home.{name}' for name in HOME_COLUMNS],
        F.col('c.before.price').alias('old_price'),
        event.alias('event'),
        (F.col('c.op') == 'd').alias('is_deleted'),
        F.timestamp_millis('c.source.ts_ms').alias('changed_at'),
        F.col('c.source.lsn').alias('lsn'),
        'raw', 'topic', 'partition', 'offset', 'kafka_timestamp',
        F.current_timestamp().alias('ingested_at'),
    )


def newest_versions(changes):
    newest = Window.partitionBy('listing_id').orderBy(F.col('lsn').desc(), F.col('offset').desc())
    return changes.withColumn('n', F.row_number().over(newest)).where('n = 1').drop('n')


def collect(df, names):
    # Times travel as unix seconds, so a time zone can never shift them
    return [tuple(row) for row in df.select(
        *[F.col(n).cast('double').alias(n) if n == 'changed_at' else n for n in names]).collect()]


def insert(cur, table, names, rows, on_conflict):
    values = ', '.join('to_timestamp(%s)' if n == 'changed_at' else '%s' for n in names)
    execute_values(cur, f"INSERT INTO {table} ({', '.join(names)}) VALUES %s ON CONFLICT {on_conflict}",
                   rows, f'({values})')


def write_speed(changes, batch_id):
    valid = changes.where('listing_id IS NOT NULL AND lsn IS NOT NULL').cache()
    try:
        listings = collect(newest_versions(valid), LISTING_COLUMNS)
        events = collect(valid.where("event NOT IN ('existing', 'other')"), EVENT_COLUMNS)
    finally:
        valid.unpersist()
    if not listings:
        return

    updates = ', '.join(f'{c} = EXCLUDED.{c}' for c in LISTING_COLUMNS[1:])
    conn = serving.connect()
    try:
        with conn, conn.cursor() as cur:
            insert(cur, 'speed_listings', LISTING_COLUMNS, listings,
                   f'(listing_id) DO UPDATE SET {updates} WHERE EXCLUDED.lsn >= speed_listings.lsn')
            if events:
                insert(cur, 'speed_events', EVENT_COLUMNS, events, 'DO NOTHING')
            cur.execute("DELETE FROM speed_events WHERE changed_at < now() - interval '1 day'")
    finally:
        conn.close()


def report_progress(spark, reported):
    """Stores how each query is doing, for Grafana. Never stops the stream itself."""
    rows = []
    for query in spark.streams.active:
        progress = query.lastProgress
        if progress and progress['timestamp'] != reported.get(query.name):
            reported[query.name] = progress['timestamp']
            behind = (progress['sources'][0].get('metrics') or {}).get('maxOffsetsBehindLatest')
            rows.append((query.name, progress['batchId'], progress['numInputRows'],
                         progress['durationMs'].get('triggerExecution', 0), None if behind is None else int(float(behind))))
    if not rows:
        return
    try:
        conn = serving.connect()
        try:
            with conn, conn.cursor() as cur:
                execute_values(cur, 'INSERT INTO monitoring.stream_progress (query, batch_id, rows, batch_ms, behind) VALUES %s', rows)
        finally:
            conn.close()
    except psycopg2.Error as e:
        print(f'Progress not stored: {e}', flush=True)


def ensure_topic(broker):
    admin = KafkaAdminClient(bootstrap_servers=[broker])
    try:
        admin.create_topics([NewTopic(TOPIC, num_partitions=3, replication_factor=1)])
    except TopicAlreadyExistsError:
        pass
    finally:
        admin.close()


def main():
    broker = os.getenv('KAFKA_BOOTSTRAP_SERVERS', 'kafka:29092')
    ensure_topic(broker)
    conn = serving.connect()
    with conn, conn.cursor() as cur:
        serving.create_tables(cur)
    conn.close()

    spark = get_spark('listings_stream')
    spark.conf.set('spark.sql.shuffle.partitions', '2')
    # Merge the many small files a stream produces
    spark.conf.set('spark.databricks.delta.autoCompact.enabled', 'true')

    def read_changes():
        messages = (
            spark.readStream.format('kafka')
            .option('kafka.bootstrap.servers', broker)
            .option('subscribe', TOPIC)
            .option('startingOffsets', 'earliest')
            .option('maxOffsetsPerTrigger', 20000)
            .load()
        )
        return parse_changes(messages)

    (read_changes().writeStream.queryName('speed')
        .foreachBatch(write_speed)
        .option('checkpointLocation', f'{CHECKPOINTS}/speed')
        .trigger(processingTime=f'{SPEED_SECONDS} seconds')
        .start())
    (read_changes().coalesce(1).writeStream.queryName('bronze')
        .format('delta')
        .option('checkpointLocation', f'{CHECKPOINTS}/bronze_delta')
        .trigger(processingTime=f'{BRONZE_SECONDS} seconds')
        .start(BRONZE_CHANGES))
    print('Streaming listing changes', flush=True)
    # Raises when either query fails, so the container exits and is restarted
    reported = {}
    while not spark.streams.awaitAnyTermination(5):
        report_progress(spark, reported)


if __name__ == '__main__':
    main()
