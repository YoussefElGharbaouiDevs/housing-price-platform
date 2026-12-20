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
| Data Lake (Bronze) | MinIO (S3-compatible) | Raw parquet storage |
| Processing Engine | dbt + DuckDB | Data transformations |
| Data Warehouse | PostgreSQL | Analytical serving layer |
| Orchestration | Apache Airflow | DAG scheduling & automation |
| Change Data Capture | Debezium | Streams database changes to Kafka |
| Stream Processing | Spark Structured Streaming | Real-time path |
| Web App | FastAPI + JavaScript | Market dashboard and price estimates |
| Price Prediction | scikit-learn | Home price estimates with a range |
| Data Catalog | dbt Docs | Lineage & documentation |
| Infrastructure | Docker Compose | Containerized environment |

---

# Pipeline Architecture

```text
                    +----------------------+
                    |  Housing CSV Dataset |
                    +----------+-----------+
                               |
                               v
                    +----------------------+
                    | Kafka Producer       |
                    +----------+-----------+
                               |
                               v
                    +----------------------+
                    | Apache Kafka         |
                    | Topic: housing_raw   |
                    +----------+-----------+
                               |
                               v
                    +----------------------+
                    | Kafka Consumer       |
                    +----------+-----------+
                               |
                               v
                    +----------------------+
                    | MinIO Data Lake      |
                    | Bronze Layer         |
                    +----------+-----------+
                               |
                               v
                    +----------------------+
                    | dbt + DuckDB         |
                    | Transformations      |
                    +----------+-----------+
                               |
                               v
                    +----------------------+
                    | PostgreSQL Warehouse |
                    | Gold Layer           |
                    +----------+-----------+
                               |
                +--------------+--------------+
                |                             |
                v                             v
     +-------------------+       +----------------------+
     | Web App           |       | dbt Docs & Lineage   |
     | Market & Prices   |       | Data Catalog         |
     +-------------------+       +----------------------+
```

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
├── ingestion/
├── ml/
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

## 3. Start the Infrastructure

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
Batch, daily:  CSV + FRED -> Kafka -> Spark -> Bronze -> dbt --------------+
                                                 ^                         |
Speed, ~5 s:   source-db -> Debezium -> Kafka -> Spark Streaming -> speed -+-> Gold views -> Web App
```

- **source-db** is the PostgreSQL database of a fictional listing site. No public
  live feed exists, so `simulator` changes it, using homes copied from the dataset.
- **Debezium** captures every insert, update and delete into the topic
  `live.public.listings`.
- **stream** (Spark Structured Streaming) updates `speed_listings` every 5 seconds
  and stores every change in `s3://bronze/cdc_listings` every 5 minutes.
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

# Price Prediction Model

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

# Access Services

| Service | URL |
|---|---|
| Web App | http://localhost:8000 |
| Airflow UI | http://localhost:8080 |
| Debezium API | http://localhost:8083/connectors/listings/status |
| MinIO UI | http://localhost:9002 |
| dbt Docs | http://localhost:8081 |

---

# Author

Youssef EL Gharbaoui

Data Engineering • DataOps • Analytics Engineering • AI
