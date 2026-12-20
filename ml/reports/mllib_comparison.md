# Spark MLlib model comparison

Trained 2026-12-20 20:09 UTC on 499,839 homes and tested on 148,304 unseen homes. Settings were tuned with 3-fold cross-validation on 79,611 training homes.

| Algorithm | Settings tried | Best settings | CV error (RMSE, log) | Typical error | Within 20% | R² (log) | Minutes |
|---|---|---|---|---|---|---|---|
| Random Forest (champion) | 4 | maxDepth=12, minInstancesPerNode=1 | 0.3431 | 16.3% | 58% | 0.829 | 3.7 |
| Gradient-Boosted Trees | 4 | maxDepth=5, stepSize=0.2 | 0.3489 | 16.9% | 57% | 0.826 | 3.8 |
| Linear Regression | 6 | regParam=0.0001, elasticNetParam=1.0 | 0.3498 | 17.5% | 56% | 0.814 | 0.2 |
| scikit-learn, used by the web app | – | – | – | 14.4% | 63% | – | – |

- **Typical error**: half of the predictions are closer than this to the listed price.
- The champion is chosen by cross-validation error, not by its test score.
- The scikit-learn model has its own test homes: also 10% of the data, but not the same ones.

## What matters most to the champion (Random Forest)

| Feature | Weight |
|---|---|
| loc_zip | 0.275 |
| log_sqft | 0.238 |
| loc_city | 0.161 |
| bathrooms | 0.157 |
| loc_zip3 | 0.088 |
| bedrooms | 0.026 |
| log_lot | 0.026 |
| loc_state | 0.025 |
| has_lot | 0.003 |

`loc_*` is the usual price per sqft in the state, 3-digit zip area, city and zip code.
