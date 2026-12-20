import sys
from pathlib import Path

import pandas as pd
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parents[1]))
import app as web  # noqa: E402

HOME = {'state': 'Texas', 'city': 'Austin', 'zip_code': '78704', 'bedrooms': 2, 'bathrooms': 2, 'sqft': 1100}


class FakeModel:
    homes_in_zip = 78

    def predict(self, homes):
        assert homes.loc[0, 'zip_code'] == '78704'
        return pd.DataFrame([{'low': 395443.2, 'mid': 671696.4, 'high': 972087.1,
                              'homes_in_zip': self.homes_in_zip, 'homes_in_city': 1321}] * len(homes))


@pytest.fixture
def client(monkeypatch):
    calls = []

    def fake_query(sql, params=()):
        calls.append((sql, params))
        return [{'price': 650000.0, 'bedrooms': 2, 'bathrooms': 2, 'sqft': 1090.0, 'acre_lot': None}]

    monkeypatch.setattr(web, 'query', fake_query)
    monkeypatch.setattr(web, 'places_cache', web.Cached(
        lambda: {'Texas': {'Austin': {'78704': 78, '78701': 90}, 'Abilene': {'79601': 5}}, 'Ohio': {}}))
    monkeypatch.setattr(web, 'dashboard_cache', web.Cached(
        lambda: {'overview': {'current_mortgage_rate': 6.0}, 'states': [], 'segments': []}))
    monkeypatch.setattr(web.model_store, 'get', lambda: FakeModel())
    c = TestClient(web.app)
    c.calls = calls
    return c


def test_places_drill_down(client):
    assert client.get('/api/places').json() == ['Ohio', 'Texas']
    assert client.get('/api/places?state=Texas').json() == ['Abilene', 'Austin']
    zips = client.get('/api/places?state=Texas&city=Austin').json()
    assert [z['zip_code'] for z in zips] == ['78701', '78704']
    assert client.get('/api/places?state=Nowhere').status_code == 404
    assert client.get('/api/places?state=Texas&city=Nowhere').status_code == 404


def test_estimate(client):
    r = client.post('/api/estimate', json=HOME)
    body = r.json()
    assert r.status_code == 200
    assert (body['low'], body['mid'], body['high']) == (395000, 672000, 972000)
    assert body['limited_data'] is False
    # 80% of 672,000 over 30 years at 6%
    assert body['monthly_payment'] == pytest.approx(3223, abs=1)
    assert len(body['similar_homes']) == 1
    sizes = [point['sqft'] for point in body['curve']]
    assert (sizes[0], sizes[-1]) == (550, 2200) and sizes == sorted(sizes)


def test_cube_fixes_the_dimensions_that_are_not_shown(client, monkeypatch):
    calls = []
    monkeypatch.setattr(web, 'query', lambda sql, params=(): calls.append((sql, params)) or [])
    r = client.get('/api/cube', params={'rows': 'status', 'cols': 'bedrooms', 'state': 'Texas', 'status': 'Sold'})
    assert r.status_code == 200
    # The filter on status is ignored, because status is already shown
    assert calls[0][1] == ('Texas', 'All', 'All')


def test_cube_rejects_unknown_names(client):
    for params in ({'rows': 'state', 'cols': 'state'}, {'rows': 'price; DROP TABLE x'}, {'measure': 'secret'}):
        assert client.get('/api/cube', params=params).status_code == 422


def test_live_combines_both_paths(client, monkeypatch):
    def fake_query(sql, params=()):
        if 'serving_merges' in sql:
            return [{'total_listings': 110, 'live_listings': 10, 'for_sale': 8, 'sold': 2, 'last_merge': None}]
        if 'GROUP BY layer' in sql:
            return [{'layer': 'speed', 'listings': 10}]
        return [{'seconds': None}] if 'PERCENTILE_CONT' in sql else []
    monkeypatch.setattr(web, 'query', fake_query)
    body = client.get('/api/live').json()
    assert (body['total_listings'], body['from_batch'], body['from_speed']) == (110, 0, 10)
    assert body['typical_delay'] is None and body['events'] == []


def test_price_curve_stays_within_supported_sizes(client):
    for sqft in (200, 15000):
        sizes = [p['sqft'] for p in client.post('/api/estimate', json={**HOME, 'sqft': sqft}).json()['curve']]
        assert min(sizes) >= 200 and max(sizes) <= 15000


def test_dashboard_adds_the_national_monthly_payment(monkeypatch):
    overview = {'national_avg_price': 100000.0, 'current_mortgage_rate': 6.0}
    monkeypatch.setattr(web, 'query', lambda sql, params=(): [dict(overview)])
    data = web.load_dashboard()
    assert data['overview']['est_monthly_payment'] == 480
    assert {'states', 'segments', 'mix', 'trends'} <= data.keys()


def test_estimate_flags_limited_data(client, monkeypatch):
    monkeypatch.setattr(FakeModel, 'homes_in_zip', 3)
    assert client.post('/api/estimate', json=HOME).json()['limited_data'] is True


@pytest.mark.parametrize('change', [{'sqft': 50}, {'sqft': 20000}, {'bedrooms': 0}, {'bathrooms': 11},
                                    {'acre_lot': -1}, {'sqft': None}, {'bedrooms': 'x'}])
def test_estimate_rejects_unsupported_homes(client, change):
    assert client.post('/api/estimate', json={**HOME, **change}).status_code == 422


def test_estimate_rejects_unknown_place(client):
    assert client.post('/api/estimate', json={**HOME, 'zip_code': '79601'}).status_code == 404


def test_city_sort_is_whitelisted_and_state_is_a_parameter(client):
    assert client.get('/api/cities?sort=price;drop table x').status_code == 422
    evil = "Texas' OR 1=1 --"
    assert client.get('/api/cities', params={'state': evil, 'sort': 'median_price'}).status_code == 200
    sql, params = client.calls[-1]
    assert evil not in sql and evil in params


def test_missing_model_gives_a_clear_message(monkeypatch, tmp_path):
    monkeypatch.setattr(web, 'MODEL_PATH', tmp_path / 'none.joblib')
    with pytest.raises(HTTPException) as e:
        web.ModelStore().get()
    assert e.value.status_code == 503 and 'not been trained' in e.value.detail


def test_cache_keeps_old_value_when_refresh_fails():
    results = [{'v': 1}, HTTPException(503, 'down')]

    def load():
        r = results.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    cache = web.Cached(load)
    assert cache.get() == {'v': 1}
    cache.expires = 0
    assert cache.get() == {'v': 1}


def test_page_is_served(client):
    assert 'text/html' in client.get('/').headers['content-type']
