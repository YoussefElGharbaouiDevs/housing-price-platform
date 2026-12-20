"""Simulates a busy listing site by changing rows in the source database.

There is no public live feed of US listings, so homes are copied from the real
dataset with a slightly different price, then repriced and sold over time.
"""
import os
import random
import time

import psycopg2

import serving

SECONDS_BETWEEN_CHANGES = float(os.getenv('SIMULATOR_SECONDS', '2'))
MAX_FOR_SALE = 2000


def connect_source():
    conn = psycopg2.connect(
        host=os.getenv('SOURCE_DB_HOST', 'source-db'), dbname='listings',
        user=os.getenv('SOURCE_DB_USER', 'listings'), password=os.getenv('SOURCE_DB_PASSWORD', 'listings'))
    conn.autocommit = True
    return conn


def sample_homes():
    conn = serving.connect()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT price, bedrooms, bathrooms, sqft, city, state, zip_code
                           FROM gold_homes TABLESAMPLE SYSTEM (0.2) ORDER BY random() LIMIT 500""")
            return cur.fetchall()
    finally:
        conn.close()


def make_change(cur, homes):
    cur.execute("SELECT count(*) FROM listings WHERE status = 'for_sale'")
    for_sale = cur.fetchone()[0]
    action = random.choices(['new', 'price', 'sold'], weights=[55, 30, 15])[0]
    if for_sale < 10:
        action = 'new'
    elif for_sale >= MAX_FOR_SALE:
        action = 'sold'

    if action == 'new':
        price, *home = homes.pop()
        price = round(float(price) * random.uniform(0.92, 1.12), -2)
        cur.execute("""INSERT INTO listings (price, bedrooms, bathrooms, sqft, city, state, zip_code)
                       VALUES (%s, %s, %s, %s, %s, %s, %s)""", (price, *home))
        return
    pick = "(SELECT id FROM listings WHERE status = 'for_sale' ORDER BY random() LIMIT 1)"
    if action == 'price':
        # Most price changes are cuts
        cur.execute(f"""UPDATE listings SET price = round(price * %s, -2), updated_at = now()
                        WHERE id = {pick}""", (random.choice([0.93, 0.95, 0.97, 1.03]),))
    else:
        cur.execute(f"UPDATE listings SET status = 'sold', updated_at = now() WHERE id = {pick}")


def main():
    homes = []
    source = None
    while True:
        try:
            if not homes:
                homes = sample_homes()
            if source is None:
                source = connect_source()
            with source.cursor() as cur:
                make_change(cur, homes)
        except (psycopg2.Error, IndexError) as e:
            # Also the case before the first pipeline run, when there is no gold_homes yet
            print(f'Waiting for the databases: {e or "no homes to copy yet"}', flush=True)
            source = None
            time.sleep(10)
        time.sleep(random.uniform(0.5, 1.5) * SECONDS_BETWEEN_CHANGES)


if __name__ == '__main__':
    main()
