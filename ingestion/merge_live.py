"""Reconciles the two paths after the daily batch run.

Publishes the batch path's view of the live listings, then drops the speed rows
it now covers. All in one transaction, so readers never see a listing twice or missing.
"""
import serving

COLUMNS = 'listing_id, status, price, bedrooms, bathrooms, sqft, city, state, zip_code, is_deleted, changed_at, lsn'


def merge(cur):
    """Returns (live listings published, speed rows absorbed)."""
    serving.create_tables(cur)
    cur.execute('SELECT count(*) FROM serving_listings')
    before = cur.fetchone()[0]
    cur.execute('SELECT count(*) FROM live_listings_batch')
    after = cur.fetchone()[0]
    # Deleted listings are kept and marked, so this number can only grow
    if after < before:
        raise RuntimeError(f'The batch run has {after} live listings but {before} were already published. '
                           'Check that the Delta table bronze/listing_changes is complete.')
    cur.execute('DELETE FROM serving_listings')
    cur.execute(f'INSERT INTO serving_listings ({COLUMNS}) SELECT {COLUMNS} FROM live_listings_batch')
    cur.execute('DELETE FROM serving_market_base')
    cur.execute('INSERT INTO serving_market_base SELECT state, listings, price_sum FROM market_base_batch')
    cur.execute("""DELETE FROM speed_listings s USING serving_listings b
                   WHERE s.listing_id = b.listing_id AND s.lsn <= b.lsn""")
    absorbed = cur.rowcount
    cur.execute('INSERT INTO serving_merges (live_listings, absorbed) VALUES (%s, %s)', (after, absorbed))
    return after, absorbed


def main():
    conn = serving.connect()
    try:
        with conn, conn.cursor() as cur:
            published, absorbed = merge(cur)
        print(f'Published {published} live listings; {absorbed} speed rows absorbed.')
    finally:
        conn.close()


if __name__ == '__main__':
    main()
