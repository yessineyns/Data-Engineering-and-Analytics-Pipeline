import pandas as pd

from pipeline import clean as c
from pipeline.validate import standardize_column_names, validate_clean


def _prepared(raw_df):
    """Raw fixture after the formatting rules, as the row-removing rules expect it."""
    df = standardize_column_names(raw_df)
    return c.normalize_customer_id(c.standardize_text(df))


def test_standardize_text(raw_df):
    df = c.standardize_text(standardize_column_names(raw_df))

    assert df.loc[0, "description"] == "GLASS BALL"  # trimmed + upper case
    assert df.loc[9, "stock_code"] == "85123A"  # trimmed + upper case
    assert df.loc[9, "country"] == "Ireland"  # alias fixed


def test_normalize_customer_id(raw_df):
    df = c.normalize_customer_id(standardize_column_names(raw_df))

    assert df.loc[0, "customer_id"] == "13085"
    assert df.loc[9, "customer_id"] == "17850"
    assert pd.isna(df.loc[2, "customer_id"])


def test_parse_types_rejects_bad_dates(raw_df):
    df, rejected = c.parse_types(_prepared(raw_df))

    assert len(rejected) == 1
    assert rejected.iloc[0]["invoice_no"] == "489440"
    assert (rejected["reject_reason"] == "unparseable_value").all()
    assert pd.api.types.is_integer_dtype(df["quantity"])
    assert pd.api.types.is_datetime64_any_dtype(df["invoice_ts"])


def test_remove_duplicates_keeps_first(raw_df):
    df, rejected = c.remove_duplicates(_prepared(raw_df))

    assert len(rejected) == 1
    assert (df["invoice_no"] == "489434").sum() == 1


def test_duplicates_detected_after_text_cleanup():
    df = pd.DataFrame({"stock_code": [" 85048", "85048 "], "x": [1, 1]})
    df["stock_code"] = df["stock_code"].str.strip()

    _, rejected = c.remove_duplicates(df)

    assert len(rejected) == 1


def test_flag_cancellations(raw_df):
    df = c.flag_cancellations(_prepared(raw_df))

    assert df.loc[3, "is_cancellation"]
    assert not df.loc[0, "is_cancellation"]


def test_remove_non_products():
    df = pd.DataFrame({"stock_code": ["85048", "POST", "GIFT_0001_20", "TEST001", "DCGS0058"]})

    kept, rejected = c.remove_non_products(df)

    assert list(kept["stock_code"]) == ["85048", "DCGS0058"]
    assert set(rejected["reject_reason"]) == {"non_product_code"}


def test_remove_invalid_prices():
    df = pd.DataFrame({"unit_price": [1.0, 0.0, -11062.06]})

    kept, rejected = c.remove_invalid_prices(df)

    assert list(kept["unit_price"]) == [1.0]
    assert len(rejected) == 2


def test_remove_invalid_quantities():
    df = pd.DataFrame(
        {
            "quantity": [5, -5, -20, 0, 3],
            "is_cancellation": [False, True, False, False, True],
        }
    )

    kept, rejected = c.remove_invalid_quantities(df)

    # Valid: normal sale (5) and cancellation (-5). Invalid: write-off, zero, positive cancel.
    assert list(kept["quantity"]) == [5, -5]
    assert len(rejected) == 3


def test_fill_missing_descriptions_uses_most_common():
    df = pd.DataFrame(
        {
            "stock_code": ["A", "A", "A", "A", "B"],
            "description": ["RED MUG", "RED MUG", "MUG RED", None, None],
        }
    )

    kept, rejected = c.fill_missing_descriptions(df)

    assert kept.loc[3, "description"] == "RED MUG"
    assert list(rejected["stock_code"]) == ["B"]  # nothing to fill from


def test_fill_missing_customers():
    df = pd.DataFrame({"customer_id": ["13085", None]})

    assert list(c.fill_missing_customers(df)["customer_id"]) == ["13085", "UNKNOWN"]


def test_add_line_total():
    df = pd.DataFrame({"quantity": [3, -2], "unit_price": [2.555, 1.25]})

    assert list(c.add_line_total(df)["line_total"]) == [7.67, -2.5]


def test_clean_end_to_end(raw_df):
    result = c.clean(raw_df)

    # Kept: normal sale, guest order, cancellation, filled description, Irish order.
    assert sorted(result.clean["invoice_no"]) == [
        "489434",
        "489435",
        "489439",
        "489441",
        "C489449",
    ]
    assert len(result.clean) + len(result.rejected) == len(raw_df)
    assert result.rule_counts == {
        "parse_types": 1,
        "remove_duplicates": 1,
        "remove_non_products": 1,
        "remove_invalid_prices": 1,
        "remove_invalid_quantities": 1,
        "fill_missing_descriptions": 0,
    }
    guest = result.clean.set_index("invoice_no").loc["489435"]
    assert guest["customer_id"] == "UNKNOWN"
    # The cleaned output must satisfy the data contract.
    validate_clean(result.clean)


def test_save_rejected(tmp_path, raw_df):
    result = c.clean(raw_df)
    path = c.save_rejected(result.rejected, tmp_path / "rejected.csv")

    saved = pd.read_csv(path)
    assert "reject_reason" in saved.columns
    assert len(saved) == len(result.rejected)
