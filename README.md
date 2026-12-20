# End-to-End Housing Data Pipeline

A production-like Data Engineering project designed to process, transform, and analyze US housing market data using a modern ELT architecture.

The platform simulates a real-world analytical data stack by integrating distributed ingestion, event streaming, data lake storage, orchestration, transformation, governance, machine learning, and a web application.

---

# Project Overview

This project demonstrates how modern Data Engineering systems are built using industry-standard technologies.

The pipeline automates the full lifecycle of housing data:

- ingesting raw CSV data
- streaming events through Kafka
- storing raw datasets in a data lake
- transforming data using dbt
- loading analytical models into a data warehouse
- validating data quality
- generating lineage and documentation
- estimating home prices with a machine learning model
- presenting insights and estimates in a web app

The objective is to replicate a production-grade analytics architecture while applying best practices in orchestration, governance, and containerization.

---

# Architecture & Technology Stack

| Layer | Technology | Purpose |
|---|---|---|
| Ingestion | PySpark Producer/Consumer | CSV ingestion & streaming |
| Message Broker | Apache Kafka + ZooKeeper | Event streaming |
| Lakehouse | Delta Lake on MinIO (S3-compatible) | Versioned Bronze, Silver and Gold tables |
| Processing Engine | Spark, dbt + DuckDB | Silver and cube in Spark, Gold tables in dbt |
| Data Quality | Great Expectations, dbt tests | Checks before Silver and after Gold |
| Data Warehouse | PostgreSQL | Analytical serving layer |
| Orchestration | Apache Airflow | DAG scheduling & automation |
| Change Data Capture | Debezium | Streams database changes to Kafka |
| Stream Processing | Spark Structured Streaming | Real-time path |
| Web App | FastAPI + JavaScript | Market dashboard and price estimates |
| Price Prediction | scikit-learn | Home price estimates with a range |
| Model Comparison | Spark MLlib + MLflow | Three tuned algorithms, tracked and registered |
| Monitoring | Grafana | Service health, live delay, pipeline and quality |
| Data Catalog | dbt Docs | Lineage & documentation |
| Infrastructure | Docker Compose | Containerized environment |

---

# Pipeline Architecture

```text
 CSV, FRED API ---> Kafka ---> Bronze ---> quality ---> Silver ---> Gold ---> PostgreSQL ---> Web App
                      ^        raw, with   gate         clean       dbt       (serving)       dashboards,
                      |        source and               Spark       tables,                   estimates,
 source-db --> Debezium        time                     + rejects   cube                      Explore, Live
 (live changes)       |                                               |                          ^
                      |                                               +--> MLlib, MLflow         |
                      +--------------- Spark Streaming, ~5 s ------------------------------------+

 Bronze, Silver and Gold are Delta tables in MinIO.  Airflow runs the daily path, Grafana watches everything.
```

The daily Airflow run: producer, consumer, quality gate, Silver, dbt run, dbt tests,
Gold checks, Gold export to Delta, cube, merge with the live data, catalogue, model training.

---

# Business Understanding

The real estate industry produces massive amounts of heterogeneous data that require scalable and reliable analytical infrastructures.

This project aims to simulate a modern enterprise-grade data platform capable of:

- processing housing market data end-to-end
- enabling analytical reporting
- ensuring data quality and governance
- supporting scalable transformations
- providing business-ready insights

The architecture reflects modern cloud-native ELT practices widely used in data teams today.

---

# Directory Structure

```text
.
├── airflow/
├── data/
├── dbt/
├── docs/
├── ingestion/
├── ml/
├── monitoring/
├── postgres-init/
├── web/
├── docker-compose.yml
└── README.md
```

---

# Setup Instructions

## 1. Clone the Repository

```bash
git clone https://github.com/YoussefElGharbaouiDevs/Housing-Data-Pipeline.git
cd Housing-Data-Pipeline
```

## 2. Place the Dataset

Place your housing dataset inside:

```text
data/realtor-data.csv
```

## 3. Choose the Passwords

Copy `.env.example` to `.env` and replace every value. The platform does not start
when one is missing. Set them before the first start: databases keep the password
they were created with.

## 4. Start the Infrastructure

```bash
docker-compose up -d --build
```

Spark runs in local mode inside the Airflow image (Java 17 and the Kafka/S3A
jars are included), so nothing else needs installing. Optional environment
variables for the ingestion scripts, passed to the Airflow services:

| Variable | Default |
|---|---|
| `SPARK_MASTER` | `local[4]` |
| `SPARK_DRIVER_MEMORY` | `1g` |
| `HOUSING_DATA_PATH` | `/opt/airflow/data/realtor-data.csv` |

---

# Real-Time Path (Lambda Architecture)

The platform has a large history and also needs fresh data within seconds, so it
uses two paths that meet in Gold:

```text
Batch, daily:  CSV + FRED -> Kafka -> Spark -> Delta -> dbt ---------------+
                                                 ^                         |
Speed, ~5 s:   source-db -> Debezium -> Kafka -> Spark Streaming -> speed -+-> Gold views -> Web App
```

- **source-db** is the PostgreSQL database of a fictional listing site. No public
  live feed exists, so `simulator` changes it, using homes copied from the dataset.
- **Debezium** captures every insert, update and delete into the topic
  `live.public.listings`.
- **stream** (Spark Structured Streaming) updates `speed_listings` every 5 seconds
  and stores every change in the Delta table `bronze/listing_changes` every 5 minutes.
- **merge_live_data**, in the daily DAG, publishes the batch result and drops the
  speed rows it covers. `gold_live_listings` and `gold_market_live` combine both
  paths, keeping the newest version of each listing by its database change number.

Both paths share one parsing function (`parse_changes`), so the rules are not
written twice. Simulated listings never reach the other Gold tables or the price model.

Make a change by hand and watch it on http://localhost:8000/#live:

```bash
docker-compose exec source-db psql -U listings -d listings -c "INSERT INTO listings (price, bedrooms, bathrooms, sqft, city, state, zip_code) VALUES (450000, 2, 2, 1100, 'Austin', 'Texas', '78704')"
```

| Variable | Default | Meaning |
|---|---|---|
| `SIMULATOR_SECONDS` | `2` | Average time between simulated changes |
| `SPEED_TRIGGER_SECONDS` | `5` | How often the live tables are updated |
| `BRONZE_TRIGGER_SECONDS` | `300` | How often changes are stored in the data lake |

`docker-compose stop simulator` pauses the activity. Tests:

```bash
docker-compose exec airflow-scheduler python -m unittest discover -s /opt/airflow/ingestion/tests
```

---

# Lakehouse (Delta Lake)

| Layer | Content |
|---|---|
| Bronze | Every message exactly as received, with its source, Kafka position and arrival time. Unreadable ones are kept too. |
| Silver | Typed and deduplicated. Rows that break a rule go to `silver/rejected` with the reason. |
| Gold | Business tables, the market cube and the machine learning features. |

The quality rules are written once, in `ingestion/quality.py`. Great Expectations
uses them to stop the pipeline when too many rows are bad, and Silver uses them to
set aside the individual bad rows.

```bash
docker-compose exec airflow-scheduler python /opt/airflow/ingestion/show_lakehouse.py                            # all tables
docker-compose exec airflow-scheduler python /opt/airflow/ingestion/show_lakehouse.py gold/gold_market_overview   # versions of one
```

**Cube.** `ingestion/build_cube.py` uses `GROUP BY CUBE` in Spark SQL to compute the number
of listings and the prices for every combination of state, status, price band, bedrooms and
size, with every total. The Explore page of the web app reads it.

---

# Model Comparison (Spark MLlib and MLflow)

`ml/spark/train_mllib.py` compares linear regression, a random forest and gradient-boosted
trees. Each one is tuned with 3-fold cross-validation on a sample, trained on 500,000
homes, and scored on homes it has never seen. MLflow (http://localhost:5000) records every
attempt, and the best model is registered there as `champion`.
Results: [ml/reports/mllib_comparison.md](ml/reports/mllib_comparison.md).

It is the last step of the daily run, and does nothing when the homes have not changed.

```bash
docker-compose exec -e SPARK_DRIVER_MEMORY=2g airflow-scheduler python /opt/airflow/ml/spark/train_mllib.py --force
docker-compose exec airflow-scheduler python -m unittest discover -s /opt/airflow/ml/spark/tests
```

---

# Price Prediction Model

This is the scikit-learn model behind the estimates in the web app.


Training uses the `gold_homes` table, so run the pipeline (or `dbt run`) first.

```bash
docker-compose run --rm ml                          # train, about 2 minutes
docker-compose run --rm ml python -m pytest tests   # unit tests
docker-compose run --rm ml python predict.py --state Texas --city Austin --zip 78704 --beds 2 --baths 2 --sqft 1100
```

Training saves the model to `ml/models/` (not in git) and its accuracy on unseen
homes to [ml/reports/accuracy.md](ml/reports/accuracy.md). Estimates reflect
2021-2022 US listing prices.

---

# Web App

Open http://localhost:8000 for price estimates and the market dashboard. It starts
with the rest of the stack. Estimates need a trained model (see above); a newly
trained model is picked up without a restart.

```bash
docker-compose run --rm --no-deps web python -m pytest -p no:cacheprovider tests
```

---

# Monitoring

Grafana (http://localhost:3000) opens on a live dashboard: service health, changes per
minute, delay from a change to the warehouse, duration of each pipeline step, and the result
of each quality rule. No login is needed to look at it. `ingestion/monitor.py` checks every
service every 10 seconds.

To see a failure on it, run `docker-compose stop debezium`, wait, then `docker-compose start debezium`.

---

# Governance

Catalogue, data quality, security and GDPR: [docs/GOVERNANCE.md](docs/GOVERNANCE.md).

---

# Access Services

Every address works from this computer only.


| Service | URL |
|---|---|
| Web App | http://localhost:8000 |
| Airflow UI | http://localhost:8080 |
| Debezium API | http://localhost:8083/connectors/listings/status |
| MinIO UI | http://localhost:9002 |
| dbt Docs | http://localhost:8081 |
| MLflow | http://localhost:5000 |
| Grafana | http://localhost:3000 |

---

# Author

Youssef EL Gharbaoui

Data Engineering • DataOps • Analytics Engineering • AI
