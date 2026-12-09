import pandas as pd
import pytest

from pipeline.clean import clean
from pipeline.transform import (
    UNKNOWN_CUSTOMER_KEY,
    build_dim_date,
    build_dim_product,
    build_fact_sales,
    transform,
)


@pytest.fixture
def tables(raw_df):
    return transform(clean(raw_df).clean)


def test_transform_builds_every_table(tables):
    assert list(tables) == ["dim_date", "dim_customer", "dim_product", "dim_country", "fact_sales"]


def test_dim_date_has_no_gaps():
    clean = pd.DataFrame({"invoice_ts": pd.to_datetime(["2010-12-30 10:00", "2011-01-02 09:00"])})

    dim = build_dim_date(clean)

    assert list(dim["date_key"]) == [20101230, 20101231, 20110101, 20110102]
    jan_1 = dim.set_index("date_key").loc[20110101]
    assert jan_1["day_name"] == "Saturday"
    assert jan_1["is_weekend"]
    assert jan_1["quarter"] == 1


def test_dim_customer_has_unknown_row(tables):
    dim = tables["dim_customer"].set_index("customer_id")

    assert dim.loc["UNKNOWN", "customer_key"] == UNKNOWN_CUSTOMER_KEY
    assert pd.isna(dim.loc["UNKNOWN", "first_purchase_date"])
    assert dim["customer_key"].is_unique


def test_first_purchase_ignores_cancellations(tables):
    dim = tables["dim_customer"].set_index("customer_id")

    # Customer 16321 only has a cancellation in the fixture: no first purchase.
    assert pd.isna(dim.loc["16321", "first_purchase_date"])
    assert str(dim.loc["13085", "first_purchase_date"]) == "2009-12-01"


def test_dim_product_picks_most_common_description():
    clean = pd.DataFrame(
        {
            "stock_code": ["A", "A", "A", "B"],
            "description": ["RED MUG", "RED MUG", "MUG, RED", "PLATE"],
        }
    )

    dim = build_dim_product(clean).set_index("stock_code")

    assert dim.loc["A", "description"] == "RED MUG"
    assert list(dim["product_key"]) == [1, 2]


def test_fact_rows_match_clean_rows_and_keys_exist(raw_df, tables):
    fact = tables["fact_sales"]

    assert len(fact) == len(clean(raw_df).clean)
    assert fact["sales_id"].is_unique
    assert set(fact["customer_key"]) <= set(tables["dim_customer"]["customer_key"])
    assert set(fact["product_key"]) <= set(tables["dim_product"]["product_key"])
    assert set(fact["country_key"]) <= set(tables["dim_country"]["country_key"])
    assert set(fact["date_key"]) <= set(tables["dim_date"]["date_key"])


def test_fact_build_fails_on_unmatched_dimension(raw_df, tables):
    cleaned = clean(raw_df).clean
    empty_countries = tables["dim_country"].iloc[0:0]

    with pytest.raises(ValueError, match="dimension"):
        build_fact_sales(cleaned, tables["dim_customer"], tables["dim_product"], empty_countries)
