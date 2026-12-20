"""Web API: market dashboard data and home price estimates."""
import logging
import os
import threading
import time
from pathlib import Path

import pandas as pd
import psycopg2
import psycopg2.extras
from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from price_model import PriceModel

log = logging.getLogger('uvicorn.error')
HERE = Path(__file__).parent
MODEL_PATH = Path(os.getenv('MODEL_PATH', HERE.parent / 'ml' / 'models' / 'price_model.joblib'))
CACHE_SECONDS = 600
MIN_STATE_LISTINGS = 100
MIN_CITY_LISTINGS = 50
CITY_SORTS = {
    'total_listings': 'total_listings', 'median_price': 'median_price',
    'avg_price_per_sqft': 'avg_price_per_sqft', 'avg_sqft': 'avg_sqft',
}

app = FastAPI(title='Housing Price Platform')


# ---------- data access ----------

def query(sql, params=()):
    try:
        conn = psycopg2.connect(
            host=os.getenv('POSTGRES_DW_HOST', 'localhost'), port=os.getenv('POSTGRES_DW_PORT', '5432'),
            user=os.getenv('POSTGRES_DW_USER', 'airflow'), password=os.getenv('POSTGRES_DW_PASSWORD', 'airflow'),
            dbname=os.getenv('POSTGRES_DW_DB', 'datawarehouse'), connect_timeout=5)
        try:
            with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(sql, params)
                return [dict(row) for row in cur.fetchall()]
        finally:
            conn.close()
    except psycopg2.Error as e:
        log.error('Database query failed: %s', e)
        raise HTTPException(503, 'Market data is unavailable. Check that the pipeline has run.') from e


class Cached:
    """Keep a loaded value for a while. If a refresh fails, keep serving the old one."""

    def __init__(self, load):
        self.load, self.value, self.expires = load, None, 0.0
        self.lock = threading.Lock()

    def get(self):
        with self.lock:
            if time.monotonic() >= self.expires:
                try:
                    self.value = self.load()
                    self.expires = time.monotonic() + CACHE_SECONDS
                except HTTPException:
                    if self.value is None:
                        raise
            return self.value


def load_dashboard():
    overview = query('SELECT * FROM gold_market_overview')
    if not overview:
        raise HTTPException(503, 'Market data is empty. Run the pipeline first.')
    return {
        'overview': overview[0],
        'states': query(
            """SELECT p.state, p.total_listings, p.avg_price, p.avg_price_per_sqft,
                      a.est_monthly_payment, a.affordability_tier
               FROM gold_price_stats p LEFT JOIN gold_affordability a USING (state)
               WHERE p.total_listings >= %s ORDER BY p.state""", (MIN_STATE_LISTINGS,)),
        'segments': query(
            """SELECT bedroom_segment, total_listings, avg_price, avg_sqft
               FROM gold_property_segments ORDER BY segment_sort_order"""),
    }


def load_places():
    """{state: {city: {zip: number of homes}}} for every place the model was given."""
    places = {}
    for r in query('SELECT state, city, zip_code, COUNT(*) AS homes FROM gold_homes GROUP BY 1, 2, 3'):
        places.setdefault(r['state'], {}).setdefault(r['city'], {})[r['zip_code']] = r['homes']
    if not places:
        raise HTTPException(503, 'No homes found. Run the pipeline first.')
    return places


dashboard_cache = Cached(load_dashboard)
places_cache = Cached(load_places)


class ModelStore:
    """Loads the model on first use, and again whenever it has been retrained."""

    def __init__(self):
        self.model, self.mtime, self.lock = None, None, threading.Lock()

    def get(self):
        with self.lock:
            try:
                mtime = MODEL_PATH.stat().st_mtime_ns
            except FileNotFoundError:
                raise HTTPException(503, 'The price model has not been trained yet. '
                                         'Run: docker compose run --rm ml') from None
            if mtime != self.mtime:
                self.model, self.mtime = PriceModel.load(MODEL_PATH), mtime
            return self.model


model_store = ModelStore()


# ---------- API ----------

@app.get('/api/health')
def health():
    return {'status': 'ok', 'model_trained': MODEL_PATH.exists()}


@app.get('/api/dashboard')
def dashboard():
    return dashboard_cache.get()


@app.get('/api/cities')
def cities(state: str | None = None, sort: str = 'total_listings', limit: int = Query(20, ge=1, le=100)):
    if sort not in CITY_SORTS:
        raise HTTPException(422, f'sort must be one of: {", ".join(CITY_SORTS)}')
    return query(
        f"""SELECT city, state, total_listings, median_price, avg_price_per_sqft, avg_sqft
            FROM gold_city_stats
            WHERE total_listings >= %s AND (%s::text IS NULL OR state = %s)
            ORDER BY {CITY_SORTS[sort]} DESC NULLS LAST, city LIMIT %s""",
        (MIN_CITY_LISTINGS, state, state, limit))


@app.get('/api/places')
def places(state: str | None = None, city: str | None = None):
    """States, or the cities of a state, or the zip codes of a city (most homes first)."""
    level = places_cache.get()
    if state is None:
        return sorted(level)
    if state not in level:
        raise HTTPException(404, f'Unknown state: {state}')
    if city is None:
        return sorted(level[state])
    if city not in level[state]:
        raise HTTPException(404, f'No homes known in {city}, {state}')
    zips = level[state][city]
    return [{'zip_code': z, 'homes': zips[z]} for z in sorted(zips, key=lambda z: (-zips[z], z))]


class Home(BaseModel):
    # Same limits as the training data (gold_homes.sql)
    state: str
    city: str
    zip_code: str
    bedrooms: int = Field(ge=1, le=10)
    bathrooms: int = Field(ge=1, le=10)
    sqft: float = Field(ge=200, le=15000)
    acre_lot: float | None = Field(default=None, ge=0, le=100000)


def monthly_payment(price, annual_rate_pct, down_payment=0.2, months=360):
    """Principal and interest, the same formula as gold_affordability."""
    loan, r = price * (1 - down_payment), annual_rate_pct / 100 / 12
    return loan / months if r == 0 else loan * r * (1 + r) ** months / ((1 + r) ** months - 1)


@app.post('/api/estimate')
def estimate(home: Home):
    known = places_cache.get().get(home.state, {}).get(home.city, {})
    if home.zip_code not in known:
        raise HTTPException(404, f'No homes known in {home.city}, {home.state} {home.zip_code}')
    p = model_store.get().predict(pd.DataFrame([home.model_dump()])).iloc[0]
    low, mid, high = (int(round(float(p[k]), -3)) for k in ('low', 'mid', 'high'))
    rate = dashboard_cache.get()['overview'].get('current_mortgage_rate')
    similar = query(
        """SELECT price, bedrooms, bathrooms, sqft, acre_lot FROM gold_homes
           WHERE state = %s AND city = %s AND zip_code = %s AND bedrooms = %s
             AND sqft BETWEEN %s * 0.75 AND %s * 1.25
           ORDER BY ABS(sqft - %s), ABS(bathrooms - %s), price LIMIT 5""",
        (home.state, home.city, home.zip_code, home.bedrooms, home.sqft, home.sqft, home.sqft, home.bathrooms))
    return {
        'low': low, 'mid': mid, 'high': high,
        'homes_in_zip': int(p['homes_in_zip']),
        'limited_data': int(p['homes_in_zip']) < 10,
        'mortgage_rate': rate,
        'monthly_payment': None if rate is None else round(monthly_payment(mid, rate)),
        'similar_homes': similar,
    }


app.mount('/', StaticFiles(directory=HERE / 'static', html=True), name='static')
