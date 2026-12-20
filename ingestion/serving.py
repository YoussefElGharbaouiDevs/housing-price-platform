"""Access to the serving tables that join the batch and speed paths."""
import os
from pathlib import Path

import psycopg2


def connect():
    return psycopg2.connect(
        host=os.getenv('POSTGRES_DW_HOST', 'postgres'), port=os.getenv('POSTGRES_DW_PORT', '5432'),
        dbname=os.getenv('POSTGRES_DW_DB', 'datawarehouse'),
        user=os.getenv('POSTGRES_DW_USER', 'airflow'), password=os.getenv('POSTGRES_DW_PASSWORD', 'airflow'))


def create_tables(cur):
    # The streaming job and the daily merge may start together
    cur.execute('SELECT pg_advisory_xact_lock(20261220)')
    cur.execute((Path(__file__).parent / 'live_tables.sql').read_text(encoding='utf-8'))
