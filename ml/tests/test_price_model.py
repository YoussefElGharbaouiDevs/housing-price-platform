import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
from price_model import LocationEncoder, PriceModel, home_groups, location_keys  # noqa: E402


def make_homes(n=4000, seed=0):
    rng = np.random.default_rng(seed)
    area = rng.integers(0, 4, n)
    sqft = rng.uniform(500, 4000, n)
    ppsf = np.array([100, 200, 300, 400])[area]
    return pd.DataFrame({
        'street': rng.integers(0, 10**7, n), 'state': np.where(area < 2, 'Texas', 'Ohio'),
        'city': np.array(['A', 'B', 'C', 'D'])[area],
        'zip_code': np.array(['00601', '75002', '43003', '44004'])[area],
        'bedrooms': rng.integers(1, 6, n), 'bathrooms': rng.integers(1, 4, n).astype(float),
        'sqft': sqft, 'acre_lot': np.where(rng.random(n) < .2, np.nan, rng.random(n)),
        'price': sqft * ppsf * np.exp(rng.normal(0, .1, n)),
    })


@pytest.fixture(scope='module')
def model():
    return PriceModel(max_iter=60, min_samples_leaf=20).fit(make_homes()).calibrate(make_homes(2000, seed=1))


def test_learns_location_and_range_covers_about_80_percent(model):
    test = make_homes(2000, seed=2)
    pred = model.predict(test)
    assert np.median(np.abs(pred['mid'] / test['price'] - 1)) < 0.10
    assert 0.75 < np.mean(test['price'].between(pred['low'], pred['high'])) < 0.85


def test_range_is_ordered_and_index_is_kept(model):
    pred = model.predict(make_homes(500, seed=3).iloc[100:])
    assert (pred['low'] <= pred['mid']).all() and (pred['mid'] <= pred['high']).all()
    assert pred.index[0] == 100


def test_location_text_is_normalised():
    a, b = (location_keys(pd.DataFrame([{'state': s, 'city': c, 'zip_code': z}]))
            for s, c, z in [('Texas', 'Austin', '00601'), (' texas', 'AUSTIN ', '601')])
    assert a.equals(b)


def test_unknown_zip_falls_back_to_city():
    homes = make_homes()
    keys = location_keys(homes)
    encoder = LocationEncoder().fit(keys, np.log(homes['price'] / homes['sqft']))
    known = location_keys(pd.DataFrame([{'state': 'Ohio', 'city': 'D', 'zip_code': '99999'}]))
    assert np.exp(encoder.transform(known)['loc_zip'].iloc[0]) == pytest.approx(400, rel=0.05)
    assert encoder.count(known, 'zip')[0] == 0


def test_completely_unknown_or_missing_location_still_predicts(model):
    home = {'bedrooms': 2, 'bathrooms': 1, 'sqft': 900, 'acre_lot': None}
    pred = model.predict(pd.DataFrame([
        {**home, 'state': 'Nowhere', 'city': 'X', 'zip_code': '99999'},
        {**home, 'state': None, 'city': None, 'zip_code': None},
    ]))
    assert np.isfinite(pred.to_numpy(dtype='float64')).all()
    assert (pred['homes_in_city'] == 0).all()


def test_units_at_one_address_share_a_group():
    homes = pd.DataFrame({'street': [1, 1, 2], 'zip_code': ['00601', '00601', '00601']})
    g = home_groups(homes)
    assert g[0] == g[1] != g[2]


def test_save_and_load(model, tmp_path):
    model.save(tmp_path / 'm.joblib')
    homes = make_homes(50, seed=4)
    pd.testing.assert_frame_equal(model.predict(homes), PriceModel.load(tmp_path / 'm.joblib').predict(homes))
