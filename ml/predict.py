"""Estimate one home's price from the command line."""
import argparse

import pandas as pd

from price_model import PriceModel
from train import MODEL_PATH


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--state', required=True, help='full name, e.g. Texas')
    p.add_argument('--city', required=True)
    p.add_argument('--zip', required=True, dest='zip_code')
    p.add_argument('--beds', required=True, type=int, dest='bedrooms')
    p.add_argument('--baths', required=True, type=float, dest='bathrooms')
    p.add_argument('--sqft', required=True, type=float)
    p.add_argument('--lot', type=float, dest='acre_lot', help='lot size in acres, if known')
    args = p.parse_args()
    # Same limits as the training data (gold_homes.sql)
    if not (1 <= args.bedrooms <= 10 and 1 <= args.bathrooms <= 10 and 200 <= args.sqft <= 15000):
        p.error('supported homes have 1-10 beds, 1-10 baths and 200-15,000 sqft')
    if args.acre_lot is not None and args.acre_lot < 0:
        p.error('--lot cannot be negative')

    r = PriceModel.load(MODEL_PATH).predict(pd.DataFrame([vars(args)])).iloc[0]
    print(f"Estimate: ${r.mid:,.0f}  (range ${r.low:,.0f} - ${r.high:,.0f})")
    print(f"Based on {r.homes_in_zip:,.0f} homes in this zip code and {r.homes_in_city:,.0f} in this city")
    if r.homes_in_city == 0 and r.homes_in_zip == 0:
        print('Warning: no homes known here. Check the spelling of the state, city and zip code.')
    elif r.homes_in_zip < 10:
        print('Warning: little data for this zip code, so the estimate is less reliable.')


if __name__ == '__main__':
    main()
