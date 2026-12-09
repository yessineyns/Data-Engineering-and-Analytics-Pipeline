"""Validate step: check the data's structure and measure its quality.

Two kinds of checks live here:

1. Schema checks (`validate_schema`): are the expected columns present?
   If not, the source changed and nothing downstream can be trusted, so
   the pipeline stops immediately ("fail fast").

2. Quality checks (`quality_report`, `validate_clean`): how many nulls,
   duplicates and invalid values are there? The report is produced before
   and after cleaning so the effect of each cleaning rule is measurable.
   `validate_clean` is a data contract: rules the cleaned data MUST obey
   before it is allowed into the database.
"""

import json
import logging
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)

# Raw column name -> clean snake_case name used everywhere else in the code.
COLUMN_MAP = {
    "Invoice": "invoice_no",
    "StockCode": "stock_code",
    "Description": "description",
    "Quantity": "quantity",
    "InvoiceDate": "invoice_ts",
    "Price": "unit_price",
    "Customer ID": "customer_id",
    "Country": "country",
}
REQUIRED_RAW_COLUMNS = list(COLUMN_MAP)


class SchemaError(ValueError):
    """The data does not have the expected columns."""


class DataQualityError(ValueError):
    """Cleaned data breaks one of the data contract rules."""


def validate_schema(df: pd.DataFrame, required: list[str] = REQUIRED_RAW_COLUMNS) -> None:
    """Raise SchemaError if any required column is missing or the frame is empty."""
    missing = [col for col in required if col not in df.columns]
    if missing:
        raise SchemaError(f"Missing required column(s): {', '.join(missing)}")
    if df.empty:
        raise SchemaError("The dataset is empty")
    logger.info("Schema check passed (%d columns, %s rows)", df.shape[1], f"{len(df):,}")


def standardize_column_names(df: pd.DataFrame) -> pd.DataFrame:
    """Rename raw columns to snake_case. Columns not in COLUMN_MAP are kept as-is."""
    return df.rename(columns=COLUMN_MAP)


def quality_report(df: pd.DataFrame, stage: str) -> dict:
    """Count data quality problems. Works on raw (text) and cleaned (typed) data.

    Values are converted with errors="coerce", which turns anything that
    cannot be parsed into NaN/NaT, so unparseable values can be counted.
    """
    df = standardize_column_names(df)
    quantity = pd.to_numeric(df["quantity"], errors="coerce")
    price = pd.to_numeric(df["unit_price"], errors="coerce")
    dates = pd.to_datetime(df["invoice_ts"], errors="coerce")
    invoice = df["invoice_no"].astype("string")

    report = {
        "stage": stage,
        "row_count": int(len(df)),
        "duplicate_rows": int(df.duplicated().sum()),
        "null_counts": {col: int(n) for col, n in df.isna().sum().items()},
        "unparseable_quantity": int((quantity.isna() & df["quantity"].notna()).sum()),
        "unparseable_price": int((price.isna() & df["unit_price"].notna()).sum()),
        "unparseable_date": int((dates.isna() & df["invoice_ts"].notna()).sum()),
        "non_positive_price": int((price <= 0).sum()),
        "zero_quantity": int((quantity == 0).sum()),
        "negative_quantity": int((quantity < 0).sum()),
        "cancellation_invoices": int(invoice.str.upper().str.startswith("C").sum()),
    }
    if dates.notna().any():
        report["date_range"] = [str(dates.min()), str(dates.max())]
    return report


def log_report(report: dict) -> None:
    """Write a short, readable version of the report to the log."""
    nulls = {k: v for k, v in report["null_counts"].items() if v}
    logger.info(
        "[%s] rows=%s duplicates=%s nulls=%s non_positive_price=%s negative_qty=%s",
        report["stage"],
        f"{report['row_count']:,}",
        f"{report['duplicate_rows']:,}",
        nulls or "none",
        f"{report['non_positive_price']:,}",
        f"{report['negative_quantity']:,}",
    )


def validate_clean(df: pd.DataFrame) -> None:
    """Data contract for cleaned data. Raises DataQualityError listing every broken rule."""
    required = [
        "invoice_no",
        "stock_code",
        "description",
        "quantity",
        "invoice_ts",
        "unit_price",
        "customer_id",
        "country",
        "is_cancellation",
    ]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise DataQualityError(f"Cleaned data is missing column(s): {', '.join(missing)}")

    problems = []
    null_cols = [c for c in required if df[c].isna().any()]
    if null_cols:
        problems.append(f"null values in {', '.join(null_cols)}")
    if df.duplicated().any():
        problems.append(f"{int(df.duplicated().sum())} duplicate rows")
    if (df["unit_price"] <= 0).any():
        problems.append("unit_price must be > 0")
    if (df["quantity"] == 0).any():
        problems.append("quantity must not be 0")
    bad_sign = (df["quantity"] < 0) != df["is_cancellation"]
    if bad_sign.any():
        problems.append(f"{int(bad_sign.sum())} rows where negative quantity != cancellation flag")
    if not pd.api.types.is_datetime64_any_dtype(df["invoice_ts"]):
        problems.append("invoice_ts must be a datetime column")

    if problems:
        raise DataQualityError("Cleaned data failed validation: " + "; ".join(problems))
    logger.info("Data contract passed for %s cleaned rows", f"{len(df):,}")


def write_reports(reports: list[dict], path: Path) -> Path:
    """Save the quality reports as JSON (used by the README and the dashboard)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(reports, indent=2))
    logger.info("Quality report written to %s", path)
    return path
