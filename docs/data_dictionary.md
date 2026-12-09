# Data dictionary

All tables live in the `public` schema of the `retail_dw` database. Money is in GBP.

## fact_sales

One row per invoice line (the grain of the warehouse).

| Column | Type | Description |
| --- | --- | --- |
| `sales_id` | BIGINT, PK | Surrogate key, assigned in invoice time order |
| `invoice_no` | VARCHAR(10) | Source invoice number; starts with `C` for cancellations |
| `invoice_ts` | TIMESTAMP | Date and time of the invoice |
| `date_key` | INT, FK → `dim_date` | Invoice date as `YYYYMMDD` |
| `customer_key` | INT, FK → `dim_customer` | `0` for guest orders with no customer ID |
| `product_key` | INT, FK → `dim_product` | |
| `country_key` | INT, FK → `dim_country` | Country of the customer on this invoice |
| `quantity` | INT | Units; negative for cancellations, never 0 |
| `unit_price` | NUMERIC(10,3) | Price per unit; always > 0 (a few prices have 3 decimals) |
| `line_total` | NUMERIC(12,2) | `quantity × unit_price`, rounded to pence; negative for cancellations |
| `is_cancellation` | BOOLEAN | True when the invoice number starts with `C` |

## dim_date

One row per calendar day from the first to the last invoice, including days with no sales.

| Column | Type | Description |
| --- | --- | --- |
| `date_key` | INT, PK | `YYYYMMDD`, e.g. `20101225` |
| `full_date` | DATE | |
| `year`, `quarter`, `month`, `day` | SMALLINT | |
| `month_name` | VARCHAR | `January` … `December` |
| `day_of_week` | SMALLINT | ISO weekday, 1 = Monday … 7 = Sunday |
| `day_name` | VARCHAR | `Monday` … `Sunday` |
| `is_weekend` | BOOLEAN | Saturday or Sunday |

## dim_customer

| Column | Type | Description |
| --- | --- | --- |
| `customer_key` | INT, PK | Surrogate key; `0` is the `UNKNOWN` (guest) customer |
| `customer_id` | VARCHAR(20) | Source customer ID as text, e.g. `13085` |
| `first_purchase_date` | DATE | Date of the first non-cancelled purchase; NULL for the unknown customer and for customers who only cancelled |

## dim_product

| Column | Type | Description |
| --- | --- | --- |
| `product_key` | INT, PK | |
| `stock_code` | VARCHAR(20) | Source product code, upper case |
| `description` | VARCHAR(255) | Most frequent description seen for this stock code |

## dim_country

| Column | Type | Description |
| --- | --- | --- |
| `country_key` | INT, PK | |
| `country_name` | VARCHAR(60) | Standardised name (`EIRE` → Ireland, `RSA` → South Africa, `USA` → United States). `Unspecified` and `European Community` are kept as in the source |

## v_sales (view)

`fact_sales` joined to every dimension, with readable columns (`country`, `customer_id`,
`stock_code`, `description`, `full_date`, `year`, `month`, `day_name`, …). All analytics
queries read from this view.

## etl_run_log

| Column | Type | Description |
| --- | --- | --- |
| `run_id` | SERIAL, PK | |
| `started_at`, `finished_at` | TIMESTAMP | |
| `status` | VARCHAR | `running`, `success` or `failed` |
| `rows_extracted` | INT | Raw rows read |
| `rows_loaded` | INT | Rows written to `fact_sales` |
| `rows_rejected` | INT | Rows removed by cleaning |
| `rejected_by_reason` | JSONB | e.g. `{"duplicate": 34335, "non_product_code": 5818}` |
| `error_message` | TEXT | Set when a run fails |

## Rejected rows file

`data/rejected/rejected_rows.csv` holds every removed row with its original values and a
`reject_reason`: `unparseable_value`, `duplicate`, `non_product_code`,
`non_positive_price`, `invalid_quantity` or `missing_description`.

## Known data caveats

- December 2011 only covers 1 to 9 December, so it looks like a drop on monthly charts.
- A handful of very large orders were cancelled straight away (e.g. 80,995 units of one
  product in December 2011); they appear in both gross revenue and cancelled value and
  cancel out in net revenue.
- About 23% of raw rows have no customer ID. They count toward revenue and orders but are
  excluded from customer counts and retention.
