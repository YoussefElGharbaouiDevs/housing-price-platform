"""Checks every service a few times a minute and stores the results for Grafana."""
import os
import socket
import time

import psycopg2
import requests

import serving

SECONDS = int(os.getenv('MONITOR_SECONDS', '10'))
KEEP = '7 days'


def http(url, healthy=lambda response: True):
    def check():
        response = requests.get(url, timeout=4)
        return response.ok and healthy(response)
    return check


def port(host, number):
    def check():
        with socket.create_connection((host, number), timeout=4):
            return True
    return check


def connector_running(response):
    status = response.json()
    return (status['connector']['state'] == 'RUNNING' and len(status['tasks']) > 0
            and all(task['state'] == 'RUNNING' for task in status['tasks']))


SERVICES = {
    'Source database': port('source-db', 5432),
    'Debezium': http('http://debezium:8083/connectors/listings/status', connector_running),
    'Kafka': port('kafka', 29092),
    'MinIO lakehouse': http('http://minio:9000/minio/health/live'),
    'Airflow scheduler': http('http://airflow-webserver:8080/health',
                              lambda r: r.json()['scheduler']['status'] == 'healthy'),
    'MLflow': http('http://mlflow:5000/health'),
    'Web app': http('http://web:8000/api/health'),
}


def run_check(check):
    """(is it up, how long the answer took in ms)"""
    started = time.monotonic()
    try:
        up = bool(check())
    except (OSError, ValueError, KeyError, requests.RequestException):
        up = False
    return up, (time.monotonic() - started) * 1000


def check_all(cur):
    results = {name: run_check(check) for name, check in SERVICES.items()}
    # The stream has no address to call: it is up when it reported progress recently
    cur.execute("""SELECT COALESCE(MAX(at) > now() - interval '45 seconds', false) FROM monitoring.stream_progress
                   WHERE query = 'speed'""")
    results['Spark Streaming'] = (cur.fetchone()[0], None)
    results['Data warehouse'] = (True, None)  # this query would have failed otherwise
    for name, (up, ms) in results.items():
        cur.execute('INSERT INTO monitoring.service_checks (service, up, response_ms) VALUES (%s, %s, %s)',
                    (name, up, ms))
    for table in ('service_checks', 'stream_progress'):
        cur.execute(f"DELETE FROM monitoring.{table} WHERE at < now() - interval '{KEEP}'")


def create_readers():
    """Logins that can read what they need and change nothing."""
    warehouse = os.getenv('POSTGRES_DW_DB', 'datawarehouse')
    for role, password, database, grants in [
        # Tables that dbt replaces every day stay readable through the default privileges
        ('web_reader', os.environ['WEB_DB_PASSWORD'], warehouse, [
            'REVOKE ALL ON ALL TABLES IN SCHEMA public FROM web_reader',
            """DO $$ DECLARE t text; BEGIN
                 FOR t IN SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace
                          AND relkind IN ('r', 'v') AND relname ~ '^(gold|serving|speed)_' LOOP
                     EXECUTE format('GRANT SELECT ON %I TO web_reader', t);
                 END LOOP;
               END $$""",
            'ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO web_reader']),
        ('grafana_reader', os.environ['GRAFANA_DB_PASSWORD'], warehouse, [
            'GRANT USAGE ON SCHEMA monitoring TO grafana_reader',
            'GRANT SELECT ON ALL TABLES IN SCHEMA monitoring TO grafana_reader',
            'GRANT SELECT ON speed_events, serving_merges, gold_live_listings TO grafana_reader']),
        ('grafana_reader', os.environ['GRAFANA_DB_PASSWORD'], 'airflow', [
            'GRANT SELECT ON dag_run, task_instance TO grafana_reader']),
    ]:
        conn = serving.connect(database)
        try:
            with conn, conn.cursor() as cur:
                cur.execute('SELECT 1 FROM pg_roles WHERE rolname = %s', (role,))
                cur.execute(f"{'ALTER' if cur.fetchone() else 'CREATE'} ROLE {role} LOGIN PASSWORD %s", (password,))
                cur.execute(f"ALTER ROLE {role} SET statement_timeout = '10s'")
                for grant in grants:
                    cur.execute(grant)
        finally:
            conn.close()


def main():
    conn = None
    while True:
        try:
            if conn is None:
                conn = serving.connect()
                with conn, conn.cursor() as cur:
                    serving.create_tables(cur)
                create_readers()
                print('Monitoring started', flush=True)
            with conn, conn.cursor() as cur:
                check_all(cur)
        except psycopg2.Error as e:
            print(f'Warehouse unavailable: {e}', flush=True)
            conn = None
        time.sleep(SECONDS)


if __name__ == '__main__':
    main()
