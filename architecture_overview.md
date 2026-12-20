# Housing Data Pipeline: End-to-End Architecture & Concepts

This document provides a comprehensive overview of the Housing Data Pipeline. It is designed to help you understand how the system works end-to-end and give you the talking points needed to confidently explain it to stakeholders, recruiters, or other engineers.

---

## 1. High-Level Concepts & Architecture

The project is built on modern Data Engineering principles, primarily using a **Medallion Architecture** pattern (Bronze, Silver, Gold layers) and a **Modern Data Stack** (MDS) approach.

*   **Medallion Architecture:** A data design pattern used to logically organize data in a lakehouse, with the goal of incrementally and progressively improving the structure and quality of data as it flows through the pipeline.
*   **ELT (Extract, Load, Transform):** Instead of transforming data before loading it (ETL), we extract raw data, load it into a storage layer, and *then* transform it using the power of analytical engines (dbt + DuckDB).
*   **Data Governance:** Ensuring data quality, integrity, and discoverability through automated testing and documentation.

### Architecture Diagram

```mermaid
flowchart LR
    subgraph Ingestion["Ingestion Layer"]
        CSV[Raw CSVs] -->|Producer| Kafka[Apache Kafka]
        SourceDB[(Listing site DB)] -->|Debezium| Kafka
        Kafka -->|Spark| Bronze[(Bronze <br>Delta on MinIO)]
    end

    subgraph Transformation["Transformation Layer"]
        Bronze -->|Great Expectations, Spark| Silver[(Silver <br>Delta on MinIO)]
        Silver -->|dbt + DuckDB| dbt[Gold tables]
        Silver -->|Spark SQL| Cube[Market cube]
    end

    subgraph Serving["Serving Layer"]
        dbt -->|Export| Postgres[(PostgreSQL <br>Data Warehouse)]
        Cube --> Postgres
        Kafka -->|Spark Streaming, about 5 s| Postgres
    end

    subgraph Consumption["Consumption Layer"]
        Postgres -->|Train| Model[Price Model <br>scikit-learn]
        Postgres --> Web[Web App <br>Dashboard and Estimates]
        Model --> Web
        dbt --> MLlib[Spark MLlib <br>tracked in MLflow]
    end

    subgraph Orchestration["Orchestration & Governance"]
        Airflow[Apache Airflow] -.->|Triggers| Ingestion
        Airflow -.->|Triggers| Transformation
        dbtDocs[dbt Docs Server] -.->|Catalogs| dbt
        Grafana[Grafana] -.->|Monitors| Serving
    end

    classDef storage fill:#f9f,stroke:#333,stroke-width:2px;
    classDef compute fill:#bbf,stroke:#333,stroke-width:2px;
    class Bronze,Silver,Postgres,SourceDB storage;
    class Kafka,dbt,Cube,MLlib,Airflow compute;
```

---

## 2. The Tech Stack Explained

Here is a breakdown of the specific tools used and *why* they were chosen:

| Component | Technology | Why we use it |
| :--- | :--- | :--- |
| **Message Broker** | **Apache Kafka** | Handles streaming data ingestion. It acts as a highly resilient buffer between the data source and our storage, ensuring we don't lose data if a downstream system goes offline. |
| **Lakehouse** | **Delta Lake on MinIO** | MinIO is an S3-compatible object storage. Delta adds transactions and versions to its Parquet files, so a reader never sees a half-written table and an older version can be inspected. |
| **Processing** | **Apache Spark** | Reads Kafka, writes Bronze and Silver, computes the cube and trains the MLlib models. The same parsing code serves the daily and the live path. |
| **Transformation Engine** | **DuckDB** | A fast analytical database that runs inside dbt. It reads the Silver Delta tables directly from MinIO. |
| **Transformation Logic** | **dbt (Data Build Tool)** | Handles the "T" in ELT. It allows us to write modular SQL `SELECT` statements to clean and aggregate data, treating SQL like software engineering (with version control, testing, and docs). |
| **Data Warehouse** | **PostgreSQL** | Acts as our serving layer. Once DuckDB/dbt finishes calculating the final "Gold" metrics, it pushes those small, clean tables into Postgres for fast querying by the web app and for training the price model. |
| **Orchestration** | **Apache Airflow** | The "conductor" of the orchestra. It schedules and triggers the Python scripts and dbt commands in the correct sequence, handling retries and dependency management. |
| **Price Prediction** | **scikit-learn** | Trains on the cleaned `gold_homes` table to estimate a home's price, with a low to high range. |
| **Model Comparison** | **Spark MLlib + MLflow** | Compares three algorithms with cross-validation. MLflow records every attempt and registers the best model. |
| **Monitoring** | **Grafana** | Shows service health, the delay of the live path, the pipeline steps and the quality rules. |
| **Web App** | **FastAPI + JavaScript** | Serves the market dashboard and the price estimates from one page, reading from Postgres and the trained model. |
| **Infrastructure** | **Docker Compose** | Containerizes all of the above services so the entire environment can be spun up on any machine with a single command. |

---

## 3. Step-by-Step Data Flow

If you are explaining the project, walk through the data's journey step-by-step:

### Step 1: Data Extraction (The Producer)
A Python script (`producer.py`) simulates a real-time data feed. It reads raw housing listings and FRED economic indicators (like mortgage rates) from local files/APIs and publishes them as individual events to **Kafka** topics. 

### Step 2: Data Loading to Bronze (The Consumer)
A Spark job (`consumer.py`) reads Kafka and stores every message in a **Bronze** Delta table in **MinIO**, exactly as received, with its source and arrival time. Live changes captured by Debezium arrive in Bronze through Spark Streaming.

### Step 3: Transformation to Silver & Gold
*   **Quality gate:** Great Expectations checks Bronze and stops the pipeline when too many rows break a rule.
*   **Silver** (`silver.py`, Spark): rows are typed and deduplicated. Bad rows go to `silver/rejected` with the reason.
*   **Gold** (dbt + DuckDB): business tables such as `gold_affordability` and `gold_market_overview`, which calculate prices, merge in mortgage rates and segment properties.
*   **Cube** (`build_cube.py`, Spark SQL): every total by state, status, price, bedrooms and size.

### Step 4: Export to Serving Layer (Postgres)
DuckDB only runs while dbt does, so we need a permanent place for dashboards to read from. Using a dbt `post_hook` and DuckDB's `postgres` extension, the final Gold tables are pushed directly into the **PostgreSQL Data Warehouse**.

### Step 5: Data Quality & Governance (dbt test & docs)
Airflow triggers `dbt test`. This runs automated checks against the newly created data in Postgres to ensure primary keys are `unique` and `not_null`. Finally, Airflow triggers `dbt docs generate`, which creates a fully searchable Data Catalog and lineage graph, served continuously via a dedicated web server on port 8081.

### Step 6: Consumption (Web App)
Users open the **web app** (port 8000). The market view reads the Gold tables in Postgres to show KPIs, prices by state and city, and affordability. The estimate view passes the chosen place and home details to the trained price model. The model is trained separately with `docker-compose run --rm ml`.

---

### Step 7: Machine Learning and Monitoring
The last step of the daily run compares three Spark MLlib algorithms and records them in **MLflow** (port 5000). **Grafana** (port 3000) watches the whole platform.

---

## 4. Key Talking Points (For Interviews / Presentations)

If asked about the strengths of this architecture, highlight these concepts:

*   **Separation of Compute and Storage:** By using MinIO for storage and DuckDB for transformation, we decouple the two. Either one can grow or be replaced without touching the other.
*   **Idempotency:** The pipeline is designed so that if it fails and runs again, it won't duplicate data. dbt drops and recreates the gold tables (`DROP TABLE IF EXISTS`), ensuring a clean state.
*   **Data Governance:** We treat data as a product. The pipeline isn't considered "successful" just because data moved; it must pass automated quality tests (`dbt test`) and update the data catalog (`dbt docs`).
*   **Hybrid Engine Approach:** We leverage the right tool for the job. We use DuckDB for heavy, fast, processing on Delta tables, but we serve the final lightweight results out of Postgres because Postgres handles many small, concurrent web requests well and is supported by almost every tool.
