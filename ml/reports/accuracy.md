# Price model accuracy

Trained 2026-12-20 17:24 UTC on 1,185,139 homes, range calibrated on 148,010, tested on 147,943 unseen homes.

- **Typical error**: half of the predictions are closer than this to the listed price.
- **Zip average error**: the same, for average price per sqft in the zip code times size.
- **Inside range**: listed prices that fall between the low and high estimate (target 80%).

Prices come from a US listings dataset whose dated sales are from 2021-2022, so predictions
reflect that market. The data has no property type, so flats and houses are not told apart.

## Overall

| Group | Test homes | Typical error | Zip average error | Within 20% | Inside range |
|---|---|---|---|---|---|
| All homes | 147,943 | 14.4% | 17.9% | 63% | 80% |

## By price

| Group | Test homes | Typical error | Zip average error | Within 20% | Inside range |
|---|---|---|---|---|---|
| Under $100k | 7,740 | 59.8% | 69.8% | 22% | 60% |
| $100k-$250k | 34,003 | 17.4% | 19.5% | 55% | 81% |
| $250k-$500k | 58,119 | 11.7% | 15.4% | 72% | 84% |
| $500k-$1M | 34,489 | 12.6% | 16.3% | 69% | 80% |
| Over $1M | 13,592 | 20.6% | 23.7% | 49% | 73% |

## By training homes in the zip code

| Group | Test homes | Typical error | Zip average error | Within 20% | Inside range |
|---|---|---|---|---|---|
| Under 10 homes | 6,095 | 27.1% | 30.6% | 40% | 72% |
| 10-49 homes | 23,521 | 18.6% | 21.5% | 53% | 78% |
| 50+ homes | 118,327 | 13.4% | 16.9% | 66% | 81% |

## By state

| Group | Test homes | Typical error | Zip average error | Within 20% | Inside range |
|---|---|---|---|---|---|
| Alabama | 2,013 | 16.9% | 18.4% | 57% | 82% |
| Arizona | 4,893 | 11.3% | 14.5% | 73% | 80% |
| Arkansas | 1,180 | 17.4% | 18.3% | 56% | 81% |
| California | 17,262 | 11.1% | 15.8% | 73% | 80% |
| Colorado | 2,385 | 12.6% | 19.4% | 68% | 80% |
| Connecticut | 1,123 | 16.6% | 19.4% | 59% | 80% |
| Delaware | 699 | 17.3% | 19.3% | 58% | 76% |
| District of Columbia | 551 | 13.7% | 16.3% | 70% | 79% |
| Florida | 16,713 | 15.8% | 19.2% | 59% | 80% |
| Georgia | 4,955 | 14.2% | 16.3% | 64% | 80% |
| Hawaii | 469 | 20.7% | 23.5% | 48% | 78% |
| Idaho | 1,149 | 11.9% | 15.0% | 70% | 84% |
| Illinois | 5,721 | 15.7% | 19.1% | 60% | 81% |
| Indiana | 1,264 | 18.1% | 21.9% | 53% | 80% |
| Iowa | 1,736 | 18.1% | 21.7% | 54% | 81% |
| Kansas | 1,090 | 18.5% | 21.2% | 54% | 81% |
| Kentucky | 1,678 | 16.7% | 20.0% | 58% | 81% |
| Louisiana | 1,674 | 17.5% | 18.4% | 55% | 80% |
| Maine | 232 | 28.6% | 29.7% | 38% | 69% |
| Maryland | 3,615 | 13.4% | 17.6% | 67% | 80% |
| Massachusetts | 3,455 | 12.8% | 17.4% | 68% | 80% |
| Michigan | 2,351 | 20.5% | 23.7% | 49% | 78% |
| Minnesota | 3,174 | 14.6% | 18.3% | 63% | 80% |
| Mississippi | 870 | 17.1% | 19.1% | 56% | 82% |
| Missouri | 3,070 | 17.7% | 21.0% | 54% | 81% |
| Montana | 557 | 24.2% | 28.0% | 44% | 75% |
| Nebraska | 469 | 17.4% | 19.3% | 58% | 80% |
| Nevada | 996 | 11.4% | 14.8% | 72% | 80% |
| New Hampshire | 241 | 19.3% | 23.3% | 51% | 75% |
| New Jersey | 2,245 | 15.3% | 17.1% | 61% | 79% |
| New Mexico | 1,162 | 14.7% | 16.1% | 63% | 79% |
| New York | 6,245 | 18.2% | 22.6% | 54% | 80% |
| North Carolina | 4,106 | 14.3% | 17.1% | 64% | 81% |
| North Dakota | 259 | 20.8% | 23.0% | 49% | 77% |
| Ohio | 4,285 | 17.8% | 21.9% | 55% | 81% |
| Oklahoma | 2,622 | 14.9% | 17.4% | 62% | 80% |
| Oregon | 2,386 | 12.7% | 17.0% | 68% | 80% |
| Pennsylvania | 5,440 | 17.2% | 21.2% | 56% | 80% |
| Puerto Rico | 236 | 34.1% | 39.2% | 26% | 74% |
| Rhode Island | 742 | 14.6% | 21.5% | 64% | 78% |
| South Carolina | 2,107 | 14.8% | 16.8% | 62% | 79% |
| South Dakota | 218 | 19.7% | 24.0% | 51% | 72% |
| Tennessee | 1,940 | 16.8% | 18.9% | 58% | 80% |
| Texas | 14,436 | 12.8% | 15.2% | 68% | 81% |
| Utah | 1,076 | 11.1% | 16.3% | 72% | 80% |
| Virginia | 5,051 | 12.3% | 15.8% | 69% | 80% |
| Washington | 4,619 | 11.8% | 16.2% | 70% | 79% |
| West Virginia | 775 | 20.6% | 24.9% | 49% | 77% |
| Wisconsin | 1,945 | 18.9% | 22.6% | 52% | 78% |
