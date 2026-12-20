"""House price model: location encoding plus gradient-boosted quantile models."""
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

# Broad to narrow. Each level is smoothed towards the one before it, so a zip
# code with few homes falls back to its city, then its area, then its state.
LEVELS = ['state', 'zip3', 'city', 'zip']
FEATURES = ['bedrooms', 'bathrooms', 'log_sqft', 'log_lot'] + [f'loc_{level}' for level in LEVELS]
QUANTILES = {'low': 0.1, 'mid': 0.5, 'high': 0.9}
RANGE_COVERAGE = 0.8


def location_keys(homes):
    def clean(col):
        return homes[col].astype('string').str.strip().str.lower()

    state = clean('state')
    zip_code = clean('zip_code').str.zfill(5)
    return pd.DataFrame({
        'state': state,
        'zip3': zip_code.str[:3],
        'city': state + '|' + clean('city'),
        'zip': zip_code,
    }, index=homes.index)


def home_groups(homes):
    """Stable id per street and zip, so units in one building never straddle a split."""
    return pd.util.hash_pandas_object(homes[['street', 'zip_code']], index=False).to_numpy()


class LocationEncoder:
    """Average log price per sqft for each location level."""

    def __init__(self, smoothing=15):
        self.smoothing = smoothing

    def fit(self, keys, log_ppsf):
        self.mean_ = float(np.mean(log_ppsf))
        target = pd.Series(np.asarray(log_ppsf), index=keys.index)
        self.tables_ = {level: target.groupby(keys[level]).agg(['sum', 'count']) for level in LEVELS}
        return self

    def transform(self, keys):
        value = np.full(len(keys), self.mean_)
        out = {}
        for level in LEVELS:
            table = self.tables_[level]
            total = keys[level].map(table['sum']).astype('float64').fillna(0).to_numpy()
            count = keys[level].map(table['count']).astype('float64').fillna(0).to_numpy()
            value = (total + self.smoothing * value) / (count + self.smoothing)
            out[f'loc_{level}'] = value
        return pd.DataFrame(out, index=keys.index)

    def count(self, keys, level):
        return keys[level].map(self.tables_[level]['count']).astype('float64').fillna(0).astype(int).to_numpy()


class PriceModel:
    def __init__(self, max_iter=300, min_samples_leaf=50):
        self.max_iter = max_iter
        self.min_samples_leaf = min_samples_leaf
        self.range_margin_ = 0.0

    @staticmethod
    def _features(homes, locations):
        x = pd.DataFrame({
            'bedrooms': homes['bedrooms'].astype('float64'),
            'bathrooms': homes['bathrooms'].astype('float64'),
            'log_sqft': np.log(homes['sqft'].astype('float64')),
            # Missing lot size stays missing: the trees handle it
            'log_lot': np.log1p(homes['acre_lot'].astype('float64')),
        }, index=homes.index)
        return pd.concat([x, locations], axis=1)[FEATURES]

    def fit(self, homes, inner_folds=5):
        homes = homes.reset_index(drop=True)
        keys = location_keys(homes)
        log_price = np.log(homes['price'].to_numpy(dtype='float64'))
        log_ppsf = log_price - np.log(homes['sqft'].to_numpy(dtype='float64'))

        # Training rows get location averages computed without their own price
        fold = (home_groups(homes) // 10) % inner_folds
        parts = []
        for f in range(inner_folds):
            held_out = fold == f
            encoder = LocationEncoder().fit(keys[~held_out], log_ppsf[~held_out])
            parts.append(encoder.transform(keys[held_out]))
        x = self._features(homes, pd.concat(parts).sort_index())

        self.encoder_ = LocationEncoder().fit(keys, log_ppsf)
        self.models_ = {}
        for name, q in QUANTILES.items():
            self.models_[name] = HistGradientBoostingRegressor(
                loss='quantile', quantile=q, max_iter=self.max_iter, learning_rate=0.1,
                max_leaf_nodes=127, min_samples_leaf=self.min_samples_leaf,
                early_stopping=False, random_state=0,
            ).fit(x, log_price)
            print(f"Fitted '{name}' model")
        return self

    def _predict_log(self, homes):
        keys = location_keys(homes)
        x = self._features(homes, self.encoder_.transform(keys))
        return {name: model.predict(x) for name, model in self.models_.items()}, keys

    def calibrate(self, homes):
        """Set the range margin so RANGE_COVERAGE of these unseen homes fall inside it."""
        p, _ = self._predict_log(homes)
        y = np.log(homes['price'].to_numpy(dtype='float64'))
        miss = np.maximum(p['low'] - y, y - p['high'])
        level = min(1.0, np.ceil((len(y) + 1) * RANGE_COVERAGE) / len(y))
        self.range_margin_ = float(np.quantile(miss, level))
        return self

    def predict(self, homes):
        """Price low/mid/high, plus how many training homes share the zip code and city."""
        p, keys = self._predict_log(homes)
        mid = p['mid']
        return pd.DataFrame({
            'low': np.exp(np.minimum(p['low'] - self.range_margin_, mid)),
            'mid': np.exp(mid),
            'high': np.exp(np.maximum(p['high'] + self.range_margin_, mid)),
            'homes_in_zip': self.encoder_.count(keys, 'zip'),
            'homes_in_city': self.encoder_.count(keys, 'city'),
        }, index=homes.index)

    def predict_baseline(self, homes):
        """Average price per sqft around the zip code, times size."""
        loc = self.encoder_.transform(location_keys(homes))['loc_zip']
        return np.exp(loc.to_numpy()) * homes['sqft'].to_numpy(dtype='float64')

    def save(self, path):
        joblib.dump(self, path, compress=3)

    @staticmethod
    def load(path):
        """Only load files you trained yourself: joblib files can run code."""
        return joblib.load(path)
