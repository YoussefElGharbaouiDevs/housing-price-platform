# Data governance

How the platform describes, protects and limits its data. It runs on one computer, for a school project: the last section lists what a real deployment would still need.

## 1. Data catalogue

The catalogue is **dbt Docs** (http://localhost:8081), rebuilt by every pipeline run. It holds:

- the description, origin, owner, retention and personal-data label of each source,
- the description and the quality tests of each table,
- the lineage graph, from the Silver tables to the web app, the cube and the price models.

The lakehouse adds the technical side: each Delta table keeps its versions (`ingestion/show_lakehouse.py`), and each Bronze row keeps its source and the time it arrived.

| Source | How it arrives | Personal data |
|---|---|---|
| Realtor listings (CSV) | Kafka, daily batch | Indirect: street, zip and broker codes |
| FRED indicators (API) | Kafka, daily batch | None |
| Listing site database | Debezium, live changes | None: simulated listings |

## 2. Data quality

| Where | Check | If it fails |
|---|---|---|
| Entrance of Silver | Great Expectations rules (`ingestion/quality.py`) | The pipeline stops when too many rows are bad |
| Silver | The same rules, row by row | The row goes to `silver/rejected` with the reason |
| Gold | dbt tests and Great Expectations | The pipeline stops |
| Cube and Gold export | Row counts compared with the source table | The pipeline stops |

Grafana (http://localhost:3000) shows the result of each rule in the last run.

## 3. Security

- **Passwords** are in `.env`, which Git ignores. `.env.example` lists what to fill in, and the platform refuses to start when a password is missing.
- **Network:** every port accepts connections from this computer only.
- **Least privilege:** the web app and Grafana each have their own database account. Both can only read, only the tables they need, and no query may take longer than 10 seconds.
- **Web app:** values from the user are always passed as query parameters, and dimension names are checked against a fixed list, so they cannot inject SQL.

## 4. Personal data and the GDPR (RGPD)

**What the data contains.** No names, emails, phone numbers or readable addresses. The dataset replaces streets and brokers with numeric codes. Such codes are *pseudonymised*, not anonymous: together with the zip code, the size and the price, someone with another source could recognise a home, and through it perhaps its owner. We therefore treat them as indirect personal data, even though the homes are in the United States and the GDPR may not apply to them.

| Principle (article 5) | In this project |
|---|---|
| Purpose limitation | Market statistics and price estimates only. No decision about a person. |
| Data minimisation | The broker code stops at Silver. The street code is only used to separate training and test homes. The web app shows neither. |
| Accuracy | Quality rules, rejected rows kept with their reason, newest version of each listing kept. |
| Storage limitation | Kafka: 7 days. Silver and Gold: replaced daily, with old Delta files removed after 7 days. Monitoring: 7 days. Bronze: kept, see below. |
| Integrity and confidentiality | Section 3. |
| Accountability | This document, the catalogue and the lineage graph. |

**Visitors of the web app.** There are no accounts, cookies for tracking, or external services. The home described in a price estimate is used for the answer and not stored. The server log contains IP addresses and page requests.

**Erasing a listing.** A deletion in the listing site database reaches the live tables within seconds, and Silver at the next daily run. Bronze keeps the history of changes on purpose, so an erasure request also needs a `DELETE` on the Bronze Delta table followed by `VACUUM`. This step is manual.

## 5. What a real deployment would still need

- HTTPS, and encryption of the stored files.
- A secrets manager, and regular password changes, instead of a `.env` file.
- A login for MLflow, Kafka and Debezium, which are open to anyone on this computer.
- Separate accounts for each pipeline step: they share one database and one MinIO account today.
- A retention limit and an automatic erasure procedure for Bronze.
- A processing register and a review by a data protection officer.
