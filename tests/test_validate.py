import pandas as pd
import pytest

from pipeline.validate import (
    DataQualityError,
    SchemaError,
    quality_report,
    standardize_column_names,
    validate_clean,
    validate_schema,
    write_reports,
)


def test_validate_schema_accepts_raw_data(raw_df):
    validate_schema(raw_df)  # should not raise


def test_validate_schema_reports_missing_columns(raw_df):
    with pytest.raises(SchemaError, match="Price"):
        validate_schema(raw_df.drop(columns=["Price"]))


def test_validate_schema_rejects_empty_frame(raw_df):
    with pytest.raises(SchemaError, match="empty"):
        validate_schema(raw_df.iloc[0:0])


def test_standardize_column_names(raw_df):
    df = standardize_column_names(raw_df)
    assert "customer_id" in df.columns
    assert "Customer ID" not in df.columns


def test_quality_report_counts_problems(raw_df):
    report = quality_report(raw_df, stage="raw")

    assert report["row_count"] == 10
    assert report["duplicate_rows"] == 1
    assert report["null_counts"]["customer_id"] == 2
    assert report["null_counts"]["description"] == 2
    assert report["unparseable_date"] == 1
    assert report["non_positive_price"] == 1
    assert report["negative_quantity"] == 2
    assert report["cancellation_invoices"] == 1


def _clean_frame():
    return pd.DataFrame(
        {
            "invoice_no": ["1", "C2"],
            "stock_code": ["A", "A"],
            "description": ["X", "X"],
            "quantity": [3, -3],
            "invoice_ts": pd.to_datetime(["2010-01-01", "2010-01-02"]),
            "unit_price": [1.5, 1.5],
            "customer_id": ["1", "1"],
            "country": ["France", "France"],
            "is_cancellation": [False, True],
        }
    )


def test_validate_clean_accepts_valid_data():
    validate_clean(_clean_frame())


def test_validate_clean_lists_every_problem():
    df = _clean_frame()
    df.loc[0, "unit_price"] = 0
    df.loc[1, "is_cancellation"] = False
    df.loc[0, "country"] = None

    with pytest.raises(DataQualityError) as err:
        validate_clean(df)

    message = str(err.value)
    assert "unit_price" in message
    assert "cancellation" in message
    assert "null values in country" in message


def test_write_reports(tmp_path):
    path = write_reports([{"stage": "raw", "row_count": 1}], tmp_path / "q" / "report.json")
    assert '"row_count": 1' in path.read_text()
