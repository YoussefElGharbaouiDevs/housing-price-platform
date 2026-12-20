"""Train the price model on gold_homes and write an accuracy report."""
import io
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg2

from price_model import RANGE_COVERAGE, PriceModel, home_groups

HERE = Path(__file__).parent
MODEL_PATH = HERE / 'models' / 'price_model.joblib'
REPORT_DIR = HERE / 'reports'


def load_homes():
    conn = psycopg2.connect(
        host=os.getenv('POSTGRES_DW_HOST', 'localhost'),
        port=os.getenv('POSTGRES_DW_PORT', '5432'),
        user=os.getenv('POSTGRES_DW_USER', 'airflow'),
        password=os.getenv('POSTGRES_DW_PASSWORD', 'airflow'),
        dbname=os.getenv('POSTGRES_DW_DB', 'datawarehouse'),
    )
    buffer = io.StringIO()
    with conn, conn.cursor() as cur:
        # Sorted so that reruns on the same data give the same model
        cur.copy_expert(
            """COPY (SELECT street, city, state, zip_code, bedrooms, bathrooms, sqft, acre_lot, price
                     FROM gold_homes
                     ORDER BY zip_code, street, city, state, sqft, bedrooms, bathrooms)
               TO STDOUT WITH CSV HEADER""", buffer)
    conn.close()
    buffer.seek(0)
    return pd.read_csv(buffer, dtype={'zip_code': 'string', 'city': 'string', 'state': 'string'},
                       keep_default_na=False, na_values={'acre_lot': ['']})


def score(price, pred, baseline):
    error = np.abs(pred['mid'] / price - 1)
    return {
        'homes': int(len(price)),
        'median_error': float(np.median(error)),
        'baseline_median_error': float(np.median(np.abs(baseline / price - 1))),
        'within_10pct': float(np.mean(error <= 0.10)),
        'within_20pct': float(np.mean(error <= 0.20)),
        'range_coverage': float(np.mean((price >= pred['low']) & (price <= pred['high']))),
        'median_range_width': float(np.median((pred['high'] - pred['low']) / pred['mid'])),
    }


def evaluate(model, test):
    pred, baseline = model.predict(test), model.predict_baseline(test)
    price = test['price']

    def group(mask):
        mask = np.asarray(mask)
        return score(price[mask], pred[mask], baseline[mask])

    result = {'overall': group(np.ones(len(test), dtype=bool)), 'by_price': {}, 'by_zip_data': {}, 'by_state': {}}
    for lo, hi, name in [(0, 1e5, 'Under $100k'), (1e5, 2.5e5, '$100k-$250k'), (2.5e5, 5e5, '$250k-$500k'),
                         (5e5, 1e6, '$500k-$1M'), (1e6, 1e9, 'Over $1M')]:
        result['by_price'][name] = group((price >= lo) & (price < hi))
    for lo, hi, name in [(0, 10, 'Under 10 homes'), (10, 50, '10-49 homes'), (50, 1e9, '50+ homes')]:
        result['by_zip_data'][name] = group((pred['homes_in_zip'] >= lo) & (pred['homes_in_zip'] < hi))
    counts = test['state'].value_counts()
    for state in sorted(counts[counts >= 200].index):
        result['by_state'][state] = group(test['state'] == state)
    return result


def write_report(metrics):
    def table(title, groups):
        lines = [f'## {title}', '', '| Group | Test homes | Typical error | Zip average error | Within 20% | Inside range |',
                 '|---|---|---|---|---|---|']
        for name, m in groups.items():
            lines.append(f"| {name} | {m['homes']:,} | {m['median_error']:.1%} | {m['baseline_median_error']:.1%} "
                         f"| {m['within_20pct']:.0%} | {m['range_coverage']:.0%} |")
        return lines + ['']

    results = metrics['results']
    lines = [
        '# Price model accuracy', '',
        f"Trained {metrics['trained_at']} on {metrics['train_homes']:,} homes, "
        f"range calibrated on {metrics['calibration_homes']:,}, tested on {metrics['test_homes']:,} unseen homes.", '',
        '- **Typical error**: half of the predictions are closer than this to the listed price.',
        '- **Zip average error**: the same, for average price per sqft in the zip code times size.',
        f'- **Inside range**: listed prices that fall between the low and high estimate (target {RANGE_COVERAGE:.0%}).', '',
        'Prices come from a US listings dataset whose dated sales are from 2021-2022, so predictions',
        'reflect that market. The data has no property type, so flats and houses are not told apart.', '',
    ]
    lines += table('Overall', {'All homes': results['overall']})
    lines += table('By price', results['by_price'])
    lines += table('By training homes in the zip code', results['by_zip_data'])
    lines += table('By state', results['by_state'])
    (REPORT_DIR / 'accuracy.md').write_text('\n'.join(lines), encoding='utf-8')
    (REPORT_DIR / 'metrics.json').write_text(json.dumps(metrics, indent=2) + '\n', encoding='utf-8')


def main():
    homes = load_homes()
    print(f'Loaded {len(homes):,} homes')

    # 80% train, 10% to calibrate the range, 10% to test
    fold = home_groups(homes) % 10
    train, calibration, test = homes[fold >= 2], homes[fold == 1], homes[fold == 0]
    model = PriceModel().fit(train).calibrate(calibration)

    results = evaluate(model, test)
    overall = results['overall']
    print(json.dumps(overall, indent=2))
    if overall['median_error'] >= overall['baseline_median_error']:
        raise SystemExit('Model does not beat the zip average baseline. Keeping the previous model.')

    metrics = {
        'trained_at': datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC'),
        'train_homes': len(train), 'calibration_homes': len(calibration), 'test_homes': len(test),
        'range_margin': model.range_margin_, 'results': results,
    }
    MODEL_PATH.parent.mkdir(exist_ok=True)
    REPORT_DIR.mkdir(exist_ok=True)
    tmp = MODEL_PATH.with_suffix('.tmp')
    model.save(tmp)
    tmp.replace(MODEL_PATH)
    write_report(metrics)
    print(f'Saved {MODEL_PATH} ({MODEL_PATH.stat().st_size / 1e6:.1f} MB)')


if __name__ == '__main__':
    main()
