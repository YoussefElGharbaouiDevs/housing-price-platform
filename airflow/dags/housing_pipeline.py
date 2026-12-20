from datetime import datetime, timedelta
from airflow import DAG
from airflow.operators.bash import BashOperator

default_args = {
    'owner': 'data_engineer',
    'depends_on_past': False,
    'start_date': datetime(2023, 1, 1),
    'email_on_failure': False,
    'email_on_retry': False,
    'retries': 1,
    'retry_delay': timedelta(minutes=5),
}

with DAG(
    'housing_data_pipeline',
    default_args=default_args,
    description='End-to-End Housing Data Pipeline',
    schedule_interval=timedelta(days=1),
    catchup=False,
    tags=['housing', 'dbt', 'kafka'],
) as dag:

    # 1. Ingestion: Producer
    # Runs the producer script to read CSV and send to Kafka
    run_producer = BashOperator(
        task_id='run_kafka_producer',
        bash_command='python /opt/airflow/ingestion/producer.py'
    )

    # 2. Ingestion: Consumer
    # Runs the consumer script to read from Kafka and write Bronze (Delta Lake)
    run_consumer = BashOperator(
        task_id='run_kafka_consumer',
        bash_command='python /opt/airflow/ingestion/consumer.py'
    )

    # 3. Governance: Great Expectations at the entrance of Silver
    # Stops here, leaving Silver as it was, when too many Bronze rows are bad
    gx_bronze = BashOperator(
        task_id='gx_validate_bronze_data',
        bash_command='python /opt/airflow/ingestion/quality.py'
    )

    # 4. Transformation: Silver
    # Cleans, types and deduplicates with Spark; keeps rejected rows with their reasons
    build_silver = BashOperator(
        task_id='build_silver',
        bash_command='python /opt/airflow/ingestion/silver.py'
    )

    # 5. Transformation: Gold with dbt
    # Reads Silver with DuckDB and copies the results to Postgres for the web app
    dbt_run = BashOperator(
        task_id='dbt_run',
        bash_command='cd /opt/airflow/dbt/housing_dbt && dbt run --profiles-dir . --target dev'
    )

    # 6. Governance: dbt test
    # Runs dbt tests to ensure data quality
    dbt_test = BashOperator(
        task_id='dbt_test',
        bash_command='cd /opt/airflow/dbt/housing_dbt && dbt test --profiles-dir . --target dev'
    )

    # 7. Governance: Great Expectations
    # Runs advanced data quality rules against the final Postgres Gold tables
    gx_validate = BashOperator(
        task_id='gx_validate_gold_data',
        bash_command='python /opt/airflow/dags/gx_validate.py'
    )

    # 8. Lakehouse: Gold
    # Stores the checked Gold tables in Delta Lake, keeping earlier versions
    publish_gold = BashOperator(
        task_id='publish_gold',
        bash_command='python /opt/airflow/ingestion/publish_gold.py'
    )

    # 9. Analytics: cube
    # Computes every total by state, status, price, bedrooms and size with Spark SQL
    build_cube = BashOperator(
        task_id='build_cube',
        bash_command='python /opt/airflow/ingestion/build_cube.py'
    )

    # 10. Serving: merge the batch and speed paths
    # Publishes the checked batch data and drops the live rows it now covers
    merge_live = BashOperator(
        task_id='merge_live_data',
        bash_command='python /opt/airflow/ingestion/merge_live.py'
    )

    # 11. Governance: dbt docs
    # Generates data catalog and lineage documentation
    dbt_docs = BashOperator(
        task_id='dbt_docs_generate',
        bash_command='cd /opt/airflow/dbt/housing_dbt && dbt docs generate --profiles-dir . --target dev'
    )

    # 12. Machine learning: Spark MLlib
    # Compares three tuned algorithms in MLflow. Skips the work when the homes have not changed.
    train_models = BashOperator(
        task_id='train_mllib_models',
        bash_command='python /opt/airflow/ml/spark/train_mllib.py',
        env={'SPARK_DRIVER_MEMORY': '2g', 'SPARK_MASTER': 'local[6]'},
        append_env=True,
        # Trying again would only repeat a long calculation
        retries=0,
    )

    # Define DAG dependencies
    (run_producer >> run_consumer >> gx_bronze >> build_silver >> dbt_run >> dbt_test
        >> gx_validate >> publish_gold >> build_cube >> merge_live >> dbt_docs >> train_models)
