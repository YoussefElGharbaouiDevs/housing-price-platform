"""Compares three Spark MLlib algorithms on home prices and tracks everything in MLflow.

Each algorithm is tuned with 3-fold cross-validation on a sample of the training
homes, then trained on a larger one. The best one in cross-validation is registered
as the champion. The test homes are only used for the final scores.

Runs at the end of the daily pipeline, and does nothing when the homes have not
changed since the last training. Force it with: python train_mllib.py --force
"""
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, os.getenv('INGESTION_DIR', '/opt/airflow/ingestion'))

import mlflow
from mlflow.tracking import MlflowClient
from pyspark.ml import Pipeline
from pyspark.ml.evaluation import RegressionEvaluator
from pyspark.ml.feature import VectorAssembler
from pyspark.ml.regression import GBTRegressor, LinearRegression, RandomForestRegressor
from pyspark.ml.tuning import CrossValidator, ParamGridBuilder
from pyspark.sql import functions as F

import spark_common as lake
from features import FEATURES, TEST_FOLD, build_features, location_prices

EXPERIMENT = 'housing-price'
MODEL_NAME = 'housing-price-mllib'
CODE_VERSION = 1  # change this to retrain on the same data
# Samples, the same for every algorithm, so that training fits in 2 GB of memory
TUNING_HOMES = int(os.getenv('TUNING_HOMES', '80000'))
TRAINING_HOMES = int(os.getenv('TRAINING_HOMES', '500000'))
CV_FOLDS = 3
HOMES_TABLE = f'{lake.GOLD}/gold_homes'
FEATURES_TABLE = f'{lake.GOLD}/ml_features'
LOCATIONS_TABLE = f'{lake.GOLD}/ml_location_prices'
REPORT = HERE.parent / 'reports' / 'mllib_comparison.md'
APP_MODEL_METRICS = HERE.parent / 'reports' / 'metrics.json'


def algorithms():
    """{name: (estimator, the settings to try)}"""
    common = {'featuresCol': 'features', 'labelCol': 'log_price'}
    linear = LinearRegression(**common)
    forest = RandomForestRegressor(**common, numTrees=30, subsamplingRate=0.7, seed=0)
    boosted = GBTRegressor(**common, maxIter=40, subsamplingRate=0.7, seed=0)
    return {
        'Linear Regression': (linear, ParamGridBuilder()
                              .addGrid(linear.regParam, [0.0001, 0.001, 0.01])
                              .addGrid(linear.elasticNetParam, [0.0, 1.0]).build()),
        'Random Forest': (forest, ParamGridBuilder()
                          .addGrid(forest.maxDepth, [8, 12])
                          .addGrid(forest.minInstancesPerNode, [1, 10]).build()),
        'Gradient-Boosted Trees': (boosted, ParamGridBuilder()
                                   .addGrid(boosted.maxDepth, [5, 7])
                                   .addGrid(boosted.stepSize, [0.1, 0.2]).build()),
    }


def settings(param_map):
    return {param.name: value for param, value in param_map.items()}


def score(predictions):
    """Errors in prices, not logs, so they can be read as money or percentages."""
    price, predicted = F.col('price'), F.exp('prediction')
    error = F.abs(predicted / price - 1)
    row = predictions.agg(
        F.percentile_approx(error, 0.5, 10000).alias('median_error'),
        F.avg((error <= 0.1).cast('double')).alias('within_10pct'),
        F.avg((error <= 0.2).cast('double')).alias('within_20pct'),
        F.avg(F.abs(predicted - price)).alias('mae_dollars'),
        F.sqrt(F.avg(F.pow(F.col('prediction') - F.col('log_price'), 2))).alias('rmse_log'),
        (1 - F.sum(F.pow(F.col('prediction') - F.col('log_price'), 2))
         / (F.var_pop('log_price') * F.count('*'))).alias('r2_log'),
    ).first()
    return {f'test_{name}': float(value) for name, value in row.asDict().items()}


def tune_and_train(name, estimator, grid, tuning, training, test):
    """One MLflow run per algorithm, with one inside it for each combination of settings."""
    with mlflow.start_run(run_name=name, nested=True) as run:
        started = time.time()
        evaluator = RegressionEvaluator(labelCol='log_price', predictionCol='prediction', metricName='rmse')
        validated = CrossValidator(estimator=estimator, estimatorParamMaps=grid, evaluator=evaluator,
                                   numFolds=CV_FOLDS, foldCol='cv_fold', parallelism=2).fit(tuning)
        results = list(zip(grid, validated.avgMetrics, validated.stdMetrics))
        for param_map, mean, spread in results:
            tried = settings(param_map)
            with mlflow.start_run(run_name=', '.join(f'{k}={v}' for k, v in tried.items()), nested=True):
                mlflow.log_params(tried)
                mlflow.log_metrics({'cv_rmse_log': mean, 'cv_rmse_log_std': spread})
        best_map, best_rmse, _ = min(results, key=lambda r: r[1])

        # The winning settings again, on many more homes
        regressor = estimator.copy(best_map)
        assembler = VectorAssembler(inputCols=FEATURES, outputCol='features')
        model = Pipeline(stages=[assembler, regressor]).fit(training)
        metrics = score(model.transform(test))
        seconds = time.time() - started

        mlflow.set_tag('algorithm', name)
        mlflow.log_params(settings(best_map))
        mlflow.log_metrics({'cv_rmse_log': best_rmse, 'training_seconds': seconds, **metrics})
        fitted = model.stages[-1]
        weights = fitted.coefficients if name == 'Linear Regression' else fitted.featureImportances
        importance = dict(zip(FEATURES, (float(w) for w in weights.toArray())))
        mlflow.log_dict(importance, 'feature_importance.json')
        mlflow.spark.log_model(model, 'model', pip_requirements=['pyspark==3.5.3'])
        print(f"{name}: cv rmse {best_rmse:.4f}, test median error {metrics['test_median_error']:.1%}, "
              f"{seconds:.0f} s, best {settings(best_map)}", flush=True)
        return {'name': name, 'run_id': run.info.run_id, 'cv_rmse_log': best_rmse, 'settings': settings(best_map),
                'tried': len(grid), 'seconds': seconds, 'importance': importance, **metrics}


def log_app_model():
    """Adds the web app's scikit-learn model to the comparison, from its own report."""
    if not APP_MODEL_METRICS.exists():
        return None
    saved = json.loads(APP_MODEL_METRICS.read_text(encoding='utf-8'))
    overall = saved['results']['overall']
    metrics = {f'test_{k}': overall[k] for k in ('median_error', 'within_10pct', 'within_20pct')}
    with mlflow.start_run(run_name='scikit-learn (used by the web app)', nested=True):
        mlflow.set_tags({'algorithm': 'HistGradientBoosting', 'trained_at': saved['trained_at'],
                         'note': 'Trained separately, tested on its own 10% of unseen homes'})
        mlflow.log_metrics(metrics)
    return metrics


def write_report(results, champion, app_model, counts):
    lines = [
        '# Spark MLlib model comparison', '',
        f"Trained {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} on {counts['training']:,} homes and "
        f"tested on {counts['test']:,} unseen homes. Settings were tuned with {CV_FOLDS}-fold cross-validation "
        f"on {counts['tuning']:,} training homes.", '',
        '| Algorithm | Settings tried | Best settings | CV error (RMSE, log) | Typical error | Within 20% | R² (log) | Minutes |',
        '|---|---|---|---|---|---|---|---|',
    ]
    for r in sorted(results, key=lambda r: r['cv_rmse_log']):
        best = ', '.join(f'{k}={v}' for k, v in r['settings'].items())
        mark = ' (champion)' if r is champion else ''
        lines.append(f"| {r['name']}{mark} | {r['tried']} | {best} | {r['cv_rmse_log']:.4f} | {r['test_median_error']:.1%} "
                     f"| {r['test_within_20pct']:.0%} | {r['test_r2_log']:.3f} | {r['seconds'] / 60:.1f} |")
    if app_model:
        lines.append(f"| scikit-learn, used by the web app | – | – | – | {app_model['test_median_error']:.1%} "
                     f"| {app_model['test_within_20pct']:.0%} | – | – |")
    lines += [
        '', '- **Typical error**: half of the predictions are closer than this to the listed price.',
        '- The champion is chosen by cross-validation error, not by its test score.',
        '- The scikit-learn model has its own test homes: also 10% of the data, but not the same ones.', '',
        f"## What matters most to the champion ({champion['name']})", '', '| Feature | Weight |', '|---|---|',
    ]
    for feature, weight in sorted(champion['importance'].items(), key=lambda item: -abs(item[1])):
        lines.append(f'| {feature} | {weight:.3f} |')
    lines += ['', '`loc_*` is the usual price per sqft in the state, 3-digit zip area, city and zip code.', '']
    REPORT.write_text('\n'.join(lines), encoding='utf-8')
    mlflow.log_artifact(str(REPORT))


def main():
    mlflow.set_tracking_uri(os.getenv('MLFLOW_TRACKING_URI', 'http://mlflow:5000'))
    client = MlflowClient()
    experiment = mlflow.set_experiment(EXPERIMENT)

    spark = lake.get_spark('train_mllib')
    homes = spark.read.format('delta').load(HOMES_TABLE)
    count, total = homes.agg(F.count('*'), F.sum('price')).first()
    fingerprint = f'{count}-{total:.0f}-v{CODE_VERSION}'
    done = client.search_runs([experiment.experiment_id], max_results=1, filter_string=(
        f"tags.data_fingerprint = '{fingerprint}' and tags.complete = 'yes'"))
    if done and '--force' not in sys.argv:
        print(f'The homes have not changed since run {done[0].info.run_id}. Nothing to train.')
        spark.stop()
        return

    lake.overwrite_delta(build_features(homes).repartition(8), FEATURES_TABLE)
    lake.overwrite_delta(location_prices(homes).repartition(1), LOCATIONS_TABLE)
    features = spark.read.format('delta').load(FEATURES_TABLE)
    available = features.where(F.col('fold') != TEST_FOLD)
    available_homes = available.count()

    def sample(homes_wanted, seed):
        return available.sample(min(1.0, homes_wanted / available_homes), seed=seed)

    training = sample(TRAINING_HOMES, 1).cache()
    test = features.where(F.col('fold') == TEST_FOLD).cache()
    counts = {'training': training.count(), 'test': test.count()}
    tuning = VectorAssembler(inputCols=FEATURES, outputCol='features').transform(
        sample(TUNING_HOMES, 0).withColumn('cv_fold', F.col('fold') % CV_FOLDS)).select('features', 'log_price', 'cv_fold').cache()
    counts['tuning'] = tuning.count()
    print(f'Homes: {counts}', flush=True)

    with mlflow.start_run(run_name=datetime.now(timezone.utc).strftime('Comparison %Y-%m-%d %H:%M')):
        mlflow.set_tag('data_fingerprint', fingerprint)
        mlflow.log_params({f'{k}_homes': v for k, v in counts.items()})
        mlflow.log_params({'cv_folds': CV_FOLDS, 'features': ', '.join(FEATURES), 'source_table': HOMES_TABLE})
        results = [tune_and_train(name, estimator, grid, tuning, training, test)
                   for name, (estimator, grid) in algorithms().items()]
        champion = min(results, key=lambda r: r['cv_rmse_log'])
        write_report(results, champion, log_app_model(), counts)

        version = mlflow.register_model(f"runs:/{champion['run_id']}/model", MODEL_NAME)
        client.set_registered_model_alias(MODEL_NAME, 'champion', version.version)
        mlflow.log_metrics({k: v for k, v in champion.items() if k.startswith('test_')})
        mlflow.set_tags({'champion': champion['name'], 'complete': 'yes'})
    print(f"Champion: {champion['name']}, registered as {MODEL_NAME} version {version.version}")
    spark.stop()


if __name__ == '__main__':
    main()
