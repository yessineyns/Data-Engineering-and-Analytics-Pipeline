# Retail Sales Data Pipeline & Analytics Dashboard

An end-to-end data engineering project: it **extracts** one million real e-commerce
transactions, **validates and cleans** them with Pandas, **loads** them into a
PostgreSQL **star schema**, computes business **KPIs in SQL**, and serves an
interactive **Streamlit + Plotly dashboard**.

![Dashboard: sales tab](docs/images/dashboard_sales.png)

**Tech stack:** Python 3.11+ · Pandas · PostgreSQL 17 (Docker) · SQLAlchemy + psycopg 3 · SQL · Streamlit · Plotly · Pytest · Ruff

---

## Contents

- [Dataset](#dataset)
- [Architecture](#architecture)
- [Database schema](#database-schema)
- [Data cleaning](#data-cleaning)
- [KPIs and dashboard](#kpis-and-dashboard)
- [Setup](#setup)
- [Running the pipeline](#running-the-pipeline)
- [Testing](#testing)
- [Project structure](#project-structure)
- [Design decisions](#design-decisions)
- [What I would change at scale](#what-i-would-change-at-scale)

---

## Dataset

[Online Retail II](https://archive.ics.uci.edu/dataset/502/online+retail+ii) from the UCI
Machine Learning Repository (CC BY 4.0): every invoice line of a UK online gift retailer
from **1 Dec 2009 to 9 Dec 2011**, mostly sold to wholesalers.

| Column | Example | Notes |
| --- | --- | --- |
| Invoice | `489434`, `C489449` | A leading `C` means the invoice was cancelled |
| StockCode | `85123A` | Product code; some codes are postage or fees |
| Description | `WHITE HANGING HEART T-LIGHT HOLDER` | Free text, sometimes missing |
| Quantity | `12`, `-12` | Negative on cancellations |
| InvoiceDate | `2009-12-01 07:45:00` | |
| Price | `2.55` | Unit price in GBP |
| Customer ID | `17850.0` | Missing for about 23% of rows (guest orders) |
| Country | `United Kingdom`, `EIRE` | Customer's country |

It is a good teaching dataset because it is **real and messy**: 1,067,371 rows with
34,335 exact duplicates, 243,007 missing customer IDs, 6,207 zero or negative prices,
19,494 cancellation lines and non-product codes such as postage and bank charges.

---

## Architecture

A batch **ETL** pipeline. Each stage is one small Python module with its own tests.

```mermaid
flowchart LR
    A[(UCI website<br/>zip archive)] -->|download + cache| B[extract.py]
    B -->|raw DataFrame| C[validate.py<br/>schema check +<br/>quality report]
    C --> D[clean.py<br/>formatting, missing values,<br/>duplicates, invalid rows]
    D -->|rejected rows| R[/data/rejected/*.csv/]
    D -->|clean DataFrame| E[validate.py<br/>data contract]
    E --> F[transform.py<br/>star schema tables]
    F --> G[load.py<br/>COPY in one transaction]
    G --> H[(PostgreSQL<br/>star schema)]
    H --> I[sql/analytics/*.sql<br/>KPI queries]
    I --> J[Streamlit + Plotly<br/>dashboard]
    K[run.py] -. orchestrates and logs to etl_run_log .-> B
```

| Stage | Module | What it does |
| --- | --- | --- |
| Extract | `pipeline/extract.py` | Downloads the archive once (cached), reads both Excel sheets or a CSV as text, saves a raw CSV copy so later runs take seconds |
| Validate | `pipeline/validate.py` | Fails fast if columns are missing, writes a before/after quality report, enforces a data contract on the cleaned data |
| Clean | `pipeline/clean.py` | One function per rule; every removed row is kept with a `reject_reason` |
| Transform | `pipeline/transform.py` | Builds the dimension and fact tables with surrogate keys |
| Load | `pipeline/load.py` | Re-creates the schema and bulk-loads with `COPY`, all in one transaction |
| Orchestrate | `pipeline/run.py` | Runs every step, logs timings and row counts, records each run in `etl_run_log` |
| Analytics | `sql/analytics/*.sql`, `pipeline/analytics.py` | Parameterised KPI queries shared by the dashboard, the tests and the CLI |
| Dashboard | `dashboard/app.py`, `dashboard/charts.py` | Filters, KPI cards and charts on top of the SQL queries |

---

## Database schema

A **star schema**: one fact table at the grain of *one invoice line*, joined to four
small dimension tables. Full DDL: [`sql/schema.sql`](sql/schema.sql). Column details:
[`docs/data_dictionary.md`](docs/data_dictionary.md).

```mermaid
erDiagram
    fact_sales }o--|| dim_date : date_key
    fact_sales }o--|| dim_customer : customer_key
    fact_sales }o--|| dim_product : product_key
    fact_sales }o--|| dim_country : country_key

    fact_sales {
        bigint sales_id PK
        varchar invoice_no
        timestamp invoice_ts
        int date_key FK
        int customer_key FK
        int product_key FK
        int country_key FK
        int quantity
        numeric unit_price
        numeric line_total
        boolean is_cancellation
    }
    dim_date {
        int date_key PK "YYYYMMDD"
        date full_date
        smallint year
        smallint quarter
        smallint month
        varchar month_name
        smallint day_of_week "1 = Monday"
        varchar day_name
        boolean is_weekend
    }
    dim_customer {
        int customer_key PK "0 = unknown"
        varchar customer_id
        date first_purchase_date
    }
    dim_product {
        int product_key PK
        varchar stock_code
        varchar description
    }
    dim_country {
        int country_key PK
        varchar country_name
    }
```

| Table | Rows after a full run |
| --- | --- |
| `fact_sales` | 1,021,254 |
| `dim_customer` | 5,876 (incl. the Unknown row) |
| `dim_product` | 4,738 |
| `dim_date` | 739 |
| `dim_country` | 43 |

Two supporting objects: the `v_sales` view (fact joined to all dimensions, used by
every analytics query) and the `etl_run_log` table (one row per pipeline run, kept
across reloads; DDL in [`sql/etl_run_log.sql`](sql/etl_run_log.sql)).

---

## Data cleaning

Each rule is a small, named function in [`pipeline/clean.py`](pipeline/clean.py) with
its own unit test. Text is standardised **before** de-duplication so rows that differ
only by spaces or letter case are caught.

| Problem | Rule | Rows affected |
| --- | --- | --- |
| Inconsistent text | Trim spaces, upper-case codes and descriptions, `EIRE` → Ireland, `RSA` → South Africa, `USA` → United States | formatting only |
| Customer ID stored as float | `13085.0` → `13085` | formatting only |
| Unparseable numbers or dates | Reject | 0 |
| Exact duplicates | Keep the first, reject the rest | 34,335 |
| Cancellations (`C` invoices) | Keep, set `is_cancellation = true` | 17,914 kept |
| Postage, fees, adjustments, test codes | Reject (not merchandise) | 5,818 |
| Price of zero or below | Reject (samples, accounting entries) | 5,964 |
| Zero quantity, or negative on a normal invoice | Reject (stock write-offs) | 0 after the rules above |
| Missing description | Fill with that stock code's most common description | all filled |
| Missing customer ID | Keep as `UNKNOWN` (guest orders are still revenue) | 227,089 kept |

**Result: 1,067,371 raw rows → 1,021,254 loaded, 46,117 rejected.** The rejected rows
are written to `data/rejected/rejected_rows.csv` with a `reject_reason` column, and a
before/after quality report to `data/processed/quality_report.json`.

---

## KPIs and dashboard

Every KPI is a plain SQL file in [`sql/analytics/`](sql/analytics), run with the
dashboard's filters as bound parameters.

| Query | Business question | SQL techniques |
| --- | --- | --- |
| `kpi_summary.sql` | Revenue, orders, customers, average order value, cancellation rate | Conditional aggregation (`FILTER`), `COUNT(DISTINCT)` |
| `monthly_revenue.sql` | How is revenue trending month to month? | CTE, `DATE_TRUNC`, `LAG()` window function |
| `top_products.sql` | Which products earn the most? | `RANK()` window function |
| `revenue_by_country.sql` | Where do sales come from? | `SUM() OVER ()` for share of total |
| `customer_retention.sql` | Do customers come back after their first purchase? | Cohort analysis with CTEs and `AGE()` |
| `sales_by_weekday_hour.sql` | When are orders placed? | `EXTRACT`, grouping on the date dimension |

Headline results for the full period:

| KPI | Value |
| --- | --- |
| Net revenue | £18.93M (gross £19.64M minus £0.72M cancelled) |
| Orders | 39,516 |
| Known customers | 5,852 |
| Average order value | £497 |
| Invoices that were cancellations | 15.8% |
| Share of revenue from the UK | 85.4% |

Some findings the dashboard surfaces: revenue peaks every November (Christmas stock
orders from wholesalers), there are almost no orders on Saturdays (30 invoices in two years), and a typical
cohort has about 21% of its customers buying again 1 to 3 months after their first purchase.

**Dashboard features:** date range and country filters, net vs gross revenue switch,
KPI cards with change vs the previous period of equal length, monthly trend, top
products, top countries, weekday by hour heatmap, cohort retention heatmap, a data
quality tab with the last pipeline run, and a CSV download of the monthly figures.

| Customers tab | Data quality tab |
| --- | --- |
| ![Retention heatmap](docs/images/dashboard_customers.png) | ![Data quality](docs/images/dashboard_quality.png) |

---

## Setup

**Requirements:** Python 3.11 or newer, Docker Desktop, Git.

```bash
# 1. Clone and enter the project
git clone https://github.com/yessineyns/Data-Engineering-and-Analytics-Pipeline.git
cd Data-Engineering-and-Analytics-Pipeline

# 2. Create a virtual environment and install dependencies
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 3. Create your settings file (the defaults match docker-compose.yml)
cp .env.example .env               # Windows: copy .env.example .env

# 4. Start PostgreSQL (also creates the retail_dw_test database for tests)
docker compose up -d

# 5. Check the connection
python -m pipeline.db
```

<details>
<summary>No Docker? Use a local PostgreSQL install instead</summary>

Create a user and two databases, then set the same values in `.env`:

```sql
CREATE USER retail WITH PASSWORD 'retail';
CREATE DATABASE retail_dw OWNER retail;
CREATE DATABASE retail_dw_test OWNER retail;
```
</details>

---

## Running the pipeline

```bash
python -m pipeline.run                    # full ETL run (about 1 minute after the first download)
python -m pipeline.run --force-download   # re-download the dataset first
python -m pipeline.analytics              # print the headline KPIs in the terminal
streamlit run dashboard/app.py            # open the dashboard at http://localhost:8501
```

The first run downloads the archive and reads the Excel file, which takes a few
minutes; later runs reuse the cached raw CSV. Example log output:

```text
INFO  pipeline.clean: remove_duplicates            removed   34,335 rows
INFO  pipeline.clean: remove_non_products          removed    5,818 rows
INFO  pipeline.clean: remove_invalid_prices        removed    5,964 rows
INFO  pipeline.clean: Cleaning done: kept 1,021,254 rows, rejected 46,117 rows
INFO  pipeline.validate: Data contract passed for 1,021,254 cleaned rows
INFO  pipeline.load: Loaded fact_sales     1,021,254 rows
INFO  pipeline: Pipeline run 2 succeeded in 29.3s
```

Every run is recorded:

```sql
SELECT run_id, status, rows_loaded, rows_rejected, rejected_by_reason FROM etl_run_log;
```

---

## Testing

```bash
pytest                     # all tests (database tests skip themselves if Postgres is down)
pytest -m "not integration"  # unit tests only, no database needed
ruff check . && ruff format --check .
```

58 tests in total:

- **Unit tests** check every cleaning rule, the validation checks, extract (with a
  fake HTTP response, so no network), the star schema transforms and the chart builders,
  using a 10-row fixture ([`tests/conftest.py`](tests/conftest.py)) that holds one example
  of every data problem.
- **Integration tests** load that fixture into the `retail_dw_test` database and check
  that the load is idempotent, that a failed load rolls back, and that every SQL KPI
  matches the same number computed independently in Pandas.
- A **dashboard smoke test** runs the whole Streamlit app with `AppTest`.

GitHub Actions runs linting and the full test suite against a PostgreSQL service on
every push ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)).

---

## Project structure

```text
├── dashboard/
│   ├── app.py               # Streamlit layout, filters, KPI cards
│   └── charts.py            # Plotly figure builders
├── data/                    # raw/, processed/, rejected/ (git-ignored contents)
├── docker/init-test-db.sql  # creates the test database on first start
├── docs/
│   ├── data_dictionary.md
│   ├── interview_notes.md   # concepts and likely interview questions
│   └── images/
├── pipeline/
│   ├── config.py            # settings from environment / .env
│   ├── db.py                # engine + connection check
│   ├── extract.py
│   ├── validate.py
│   ├── clean.py
│   ├── transform.py
│   ├── load.py
│   ├── analytics.py         # runs sql/analytics/*.sql
│   └── run.py               # entry point
├── sql/
│   ├── schema.sql           # star schema + v_sales view
│   ├── indexes.sql          # created after the bulk load
│   ├── etl_run_log.sql
│   └── analytics/           # one file per KPI query
├── tests/
├── docker-compose.yml
├── requirements.txt
└── pyproject.toml           # pytest + ruff settings
```

---

## Design decisions

- **ETL, not ELT.** At one million rows, cleaning in Pandas is fast and each rule is easy
  to unit test. In a cloud warehouse I would load raw data first and transform it in SQL.
- **Full refresh in one transaction.** The source is a static file, so the warehouse is
  rebuilt on every run. Because it all happens in one transaction, a failure rolls back
  and the dashboard keeps showing the previous data. Running twice gives the same result.
- **Star schema with surrogate keys.** Analytical queries become simple joins, and an
  `Unknown` customer row (key 0) keeps guest orders in revenue without NULL foreign keys.
- **Cancellations are kept and flagged**, not deleted, so net revenue and cancellation
  rate can both be reported.
- **Nothing is dropped silently.** Rejected rows are saved with a reason and counted in
  `etl_run_log`.
- **`NUMERIC` for money**, never floating point, to avoid rounding errors in totals.
- **`COPY` for bulk loading and indexes built afterwards**, which is far faster than
  row-by-row inserts into an indexed table.
- **KPI logic in `.sql` files with bound parameters**: readable by analysts, reused by the
  dashboard and the tests, and safe from SQL injection.
- **Configuration through environment variables**, so no credentials are in the code.

---

## What I would change at scale

- Incremental loads (only new invoices) instead of a full refresh, using a high-water mark
  on `invoice_ts`.
- An orchestrator such as Airflow or Dagster for scheduling, retries and alerting.
- dbt for SQL transformations with built-in tests and documentation.
- Parquet files in object storage (S3/GCS) as the raw layer, and a columnar warehouse
  (BigQuery, Snowflake, or DuckDB locally) for analytics.
- A data quality framework such as Great Expectations or Pandera instead of hand-written
  checks.

---

## License and credits

Dataset: Chen, D. (2012). *Online Retail II* [Dataset]. UCI Machine Learning Repository.
https://doi.org/10.24432/C5CG6D. Licensed under CC BY 4.0.
