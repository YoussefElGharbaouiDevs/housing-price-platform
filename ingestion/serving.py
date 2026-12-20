"""Access to the serving tables that join the batch and speed paths."""
import os
from pathlib import Path

import psycopg2


def connect(database=None):
    return psycopg2.connect(
        host=os.getenv('POSTGRES_DW_HOST', 'postgres'), port=os.getenv('POSTGRES_DW_PORT', '5432'),
        dbname=database or os.getenv('POSTGRES_DW_DB', 'datawarehouse'),
        user=os.getenv('POSTGRES_DW_USER', 'airflow'), password=os.environ['POSTGRES_DW_PASSWORD'])


def create_tables(cur):
    # The streaming job, the daily merge and the monitor may start together
    cur.execute('SELECT pg_advisory_xact_lock(20261220)')
    cur.execute((Path(__file__).parent / 'live_tables.sql').read_text(encoding='utf-8'))
