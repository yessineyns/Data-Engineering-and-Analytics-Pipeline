"""Transform step: reshape the clean data into a star schema.

The clean DataFrame is one wide table. Here it is split into:

* dimension tables (who / what / where / when), one row per entity
* one fact table (the measurable events: invoice lines), which stores
  only numbers and foreign keys pointing at the dimensions

Surrogate keys (simple integers) are generated here, in Python. Because
every run is a full refresh, keys are rebuilt from scratch each time in a
deterministic (sorted) order, which keeps the code simple: no need to look
up existing keys in the database.
"""

import logging

import pandas as pd

from pipeline.clean import UNKNOWN_CUSTOMER

logger = logging.getLogger(__name__)

UNKNOWN_CUSTOMER_KEY = 0


def build_dim_date(clean: pd.DataFrame) -> pd.DataFrame:
    """One row per calendar day between the first and last invoice (no gaps).

    Including days with no sales matters: a chart of daily revenue should
    show a zero on those days, not skip them.
    """
    dates = pd.date_range(
        clean["invoice_ts"].min().normalize(), clean["invoice_ts"].max(), freq="D"
    )
    dim = pd.DataFrame({"full_date": dates})
    dim["date_key"] = dim["full_date"].dt.strftime("%Y%m%d").astype("int64")
    dim["year"] = dim["full_date"].dt.year
    dim["quarter"] = dim["full_date"].dt.quarter
    dim["month"] = dim["full_date"].dt.month
    dim["month_name"] = dim["full_date"].dt.month_name()
    dim["day"] = dim["full_date"].dt.day
    dim["day_of_week"] = dim["full_date"].dt.day_of_week + 1  # 1 = Monday ... 7 = Sunday
    dim["day_name"] = dim["full_date"].dt.day_name()
    dim["is_weekend"] = dim["day_of_week"] >= 6
    dim["full_date"] = dim["full_date"].dt.date
    columns = ["date_key", "full_date", "year", "quarter", "month", "month_name"]
    return dim[columns + ["day", "day_of_week", "day_name", "is_weekend"]]


def build_dim_customer(clean: pd.DataFrame) -> pd.DataFrame:
    """One row per customer, plus a fixed 'unknown' row (key 0) for guest orders."""
    known = clean[clean["customer_id"] != UNKNOWN_CUSTOMER]
    sales = known[~known["is_cancellation"]]
    first_purchase = sales.groupby("customer_id")["invoice_ts"].min().dt.date

    dim = pd.DataFrame({"customer_id": sorted(known["customer_id"].unique())})
    dim["customer_key"] = range(1, len(dim) + 1)
    # Customers who only ever cancelled have no first purchase (NULL).
    dim["first_purchase_date"] = dim["customer_id"].map(first_purchase)

    unknown = pd.DataFrame(
        {
            "customer_key": [UNKNOWN_CUSTOMER_KEY],
            "customer_id": [UNKNOWN_CUSTOMER],
            "first_purchase_date": [None],
        }
    )
    dim = pd.concat([unknown, dim], ignore_index=True)
    return dim[["customer_key", "customer_id", "first_purchase_date"]]


def build_dim_product(clean: pd.DataFrame) -> pd.DataFrame:
    """One row per stock code.

    The same stock code sometimes appears with slightly different
    descriptions, so the most frequent one is chosen (ties broken
    alphabetically, so the result is always the same).
    """
    counts = clean.groupby(["stock_code", "description"]).size().reset_index(name="n")
    counts = counts.sort_values(["stock_code", "n", "description"], ascending=[True, False, True])
    dim = counts.drop_duplicates("stock_code")[["stock_code", "description"]]
    dim = dim.reset_index(drop=True)
    dim.insert(0, "product_key", range(1, len(dim) + 1))
    return dim


def build_dim_country(clean: pd.DataFrame) -> pd.DataFrame:
    """One row per country."""
    dim = pd.DataFrame({"country_name": sorted(clean["country"].unique())})
    dim.insert(0, "country_key", range(1, len(dim) + 1))
    return dim


def build_fact_sales(
    clean: pd.DataFrame,
    dim_customer: pd.DataFrame,
    dim_product: pd.DataFrame,
    dim_country: pd.DataFrame,
) -> pd.DataFrame:
    """Replace descriptive columns with foreign keys to the dimensions."""
    fact = clean.sort_values(["invoice_ts", "invoice_no", "stock_code"]).reset_index(drop=True)
    fact["date_key"] = fact["invoice_ts"].dt.strftime("%Y%m%d").astype("int64")
    fact["customer_key"] = fact["customer_id"].map(
        dim_customer.set_index("customer_id")["customer_key"]
    )
    fact["product_key"] = fact["stock_code"].map(dim_product.set_index("stock_code")["product_key"])
    fact["country_key"] = fact["country"].map(dim_country.set_index("country_name")["country_key"])

    key_columns = ["customer_key", "product_key", "country_key"]
    if fact[key_columns].isna().any().any():
        raise ValueError("Some fact rows could not be matched to a dimension")

    fact[key_columns] = fact[key_columns].astype("int64")
    fact.insert(0, "sales_id", range(1, len(fact) + 1))
    return fact[
        [
            "sales_id",
            "invoice_no",
            "invoice_ts",
            "date_key",
            "customer_key",
            "product_key",
            "country_key",
            "quantity",
            "unit_price",
            "line_total",
            "is_cancellation",
        ]
    ]


def transform(clean: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Build every star schema table. Dimension tables come first (load order matters)."""
    dim_date = build_dim_date(clean)
    dim_customer = build_dim_customer(clean)
    dim_product = build_dim_product(clean)
    dim_country = build_dim_country(clean)
    fact_sales = build_fact_sales(clean, dim_customer, dim_product, dim_country)

    tables = {
        "dim_date": dim_date,
        "dim_customer": dim_customer,
        "dim_product": dim_product,
        "dim_country": dim_country,
        "fact_sales": fact_sales,
    }
    for name, df in tables.items():
        logger.info("Built %-13s %10s rows", name, f"{len(df):,}")
    return tables
