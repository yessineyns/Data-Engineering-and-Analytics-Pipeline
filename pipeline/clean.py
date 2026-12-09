"""Clean step: fix formats, handle missing values and remove invalid rows.

Design choices:

* Each rule is a small function that takes a DataFrame and returns it
  (plus the rows it removed). Small pure functions are easy to read, easy
  to unit test, and easy to reorder.
* Rows are never silently dropped. Every removed row is kept in a
  "rejected" DataFrame with a `reject_reason`, written to data/rejected/,
  so anyone can audit what the pipeline threw away and why.
* Text is standardized BEFORE de-duplication, so rows that only differ by
  extra spaces or letter case are recognised as duplicates.
"""

import logging
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from pipeline.validate import standardize_column_names

logger = logging.getLogger(__name__)

UNKNOWN_CUSTOMER = "UNKNOWN"

# Stock codes that are fees, postage, manual adjustments or tests, not merchandise.
NON_PRODUCT_CODES = {
    "POST",  # postage
    "DOT",  # dotcom postage
    "M",  # manual adjustment
    "C2",  # carriage
    "D",  # discount
    "S",  # samples
    "B",  # adjust bad debt
    "BANK CHARGES",
    "ADJUST",
    "ADJUST2",
    "AMAZONFEE",
    "PADS",  # pads to match all cushions (price 0.001)
    "CRUK",  # charity commission
}
NON_PRODUCT_PREFIXES = ("GIFT_", "TEST")  # gift vouchers and test entries

# Source spellings -> the name used in the warehouse.
COUNTRY_ALIASES = {
    "EIRE": "Ireland",
    "RSA": "South Africa",
    "USA": "United States",
}


@dataclass
class CleaningResult:
    clean: pd.DataFrame
    rejected: pd.DataFrame
    rule_counts: dict[str, int] = field(default_factory=dict)


def _split(df: pd.DataFrame, bad_mask: pd.Series, reason: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split df into (good rows, bad rows tagged with reason)."""
    bad = df[bad_mask].copy()
    bad["reject_reason"] = reason
    return df[~bad_mask].copy(), bad


# --- Formatting rules (change values, never remove rows) -------------------


def standardize_text(df: pd.DataFrame) -> pd.DataFrame:
    """Trim whitespace and make text columns consistent."""
    df = df.copy()
    df["invoice_no"] = df["invoice_no"].str.strip().str.upper()
    df["stock_code"] = df["stock_code"].str.strip().str.upper()
    # Collapse repeated inner spaces too: "GLASS  BALL " -> "GLASS BALL"
    df["description"] = df["description"].str.strip().str.replace(r"\s+", " ", regex=True)
    df["description"] = df["description"].str.upper().replace("", pd.NA)
    df["country"] = df["country"].str.strip().replace(COUNTRY_ALIASES)
    return df


def normalize_customer_id(df: pd.DataFrame) -> pd.DataFrame:
    """Customer IDs arrive as floats ("13085.0") because the column has blanks.

    IDs are labels, not numbers (you never add two customer IDs), so they are
    stored as clean text: "13085".
    """
    df = df.copy()
    df["customer_id"] = df["customer_id"].str.strip().str.replace(r"\.0$", "", regex=True)
    return df


# --- Rules that remove rows -------------------------------------------------


def parse_types(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Convert text to proper types. Rows with values that cannot be parsed are rejected."""
    df = df.copy()
    df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce")
    df["unit_price"] = pd.to_numeric(df["unit_price"], errors="coerce")
    df["invoice_ts"] = pd.to_datetime(df["invoice_ts"], errors="coerce", format="ISO8601")

    bad = df[["quantity", "unit_price", "invoice_ts"]].isna().any(axis=1)
    df, rejected = _split(df, bad, "unparseable_value")
    df["quantity"] = df["quantity"].astype("int64")
    return df, rejected


def remove_duplicates(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Remove exact duplicate rows, keeping the first occurrence."""
    return _split(df, df.duplicated(keep="first"), "duplicate")


def flag_cancellations(df: pd.DataFrame) -> pd.DataFrame:
    """Invoices starting with 'C' are cancellations. Keep them, but flag them."""
    df = df.copy()
    df["is_cancellation"] = df["invoice_no"].str.startswith("C")
    return df


def remove_non_products(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Remove postage, fees, adjustments and test lines (not real product sales)."""
    code = df["stock_code"]
    bad = code.isin(NON_PRODUCT_CODES) | code.str.startswith(NON_PRODUCT_PREFIXES)
    return _split(df, bad, "non_product_code")


def remove_invalid_prices(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """A price of zero or less is a free sample or accounting entry, not a sale."""
    return _split(df, df["unit_price"] <= 0, "non_positive_price")


def remove_invalid_quantities(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Quantity must be non-zero, and negative exactly when the invoice is a cancellation.

    Negative quantities on normal invoices are stock write-offs (damaged,
    lost, etc.), not customer activity.
    """
    bad = (df["quantity"] == 0) | ((df["quantity"] < 0) != df["is_cancellation"])
    return _split(df, bad, "invalid_quantity")


def fill_missing_descriptions(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Fill a missing description with the most common description for that stock code.

    If the stock code has no description anywhere, the row cannot be
    described on the dashboard, so it is rejected.
    """
    df = df.copy()
    most_common = (
        df.dropna(subset=["description"])
        .groupby("stock_code")["description"]
        .agg(lambda s: s.value_counts().index[0])
    )
    df["description"] = df["description"].fillna(df["stock_code"].map(most_common))
    return _split(df, df["description"].isna(), "missing_description")


def fill_missing_customers(df: pd.DataFrame) -> pd.DataFrame:
    """Guest orders have no customer ID. Keep them (they are real revenue) as UNKNOWN."""
    df = df.copy()
    df["customer_id"] = df["customer_id"].fillna(UNKNOWN_CUSTOMER)
    return df


def add_line_total(df: pd.DataFrame) -> pd.DataFrame:
    """Revenue for the line. Negative for cancellations, which is what we want."""
    df = df.copy()
    df["line_total"] = (df["quantity"] * df["unit_price"]).round(2)
    return df


# --- Orchestration ----------------------------------------------------------


def clean(raw: pd.DataFrame) -> CleaningResult:
    """Apply every cleaning rule in order and collect the rejected rows."""
    df = standardize_column_names(raw)
    df = standardize_text(df)
    df = normalize_customer_id(df)

    rejected_parts = []
    counts = {}

    def apply(rule):
        nonlocal df
        df, bad = rule(df)
        rejected_parts.append(bad)
        counts[rule.__name__] = len(bad)
        logger.info("%-28s removed %8s rows", rule.__name__, f"{len(bad):,}")

    apply(parse_types)
    apply(remove_duplicates)
    df = flag_cancellations(df)
    apply(remove_non_products)
    apply(remove_invalid_prices)
    apply(remove_invalid_quantities)
    apply(fill_missing_descriptions)
    df = fill_missing_customers(df)
    df = add_line_total(df)

    rejected = pd.concat(rejected_parts, ignore_index=True)
    logger.info(
        "Cleaning done: kept %s rows, rejected %s rows", f"{len(df):,}", f"{len(rejected):,}"
    )
    return CleaningResult(clean=df.reset_index(drop=True), rejected=rejected, rule_counts=counts)


def save_rejected(rejected: pd.DataFrame, path: Path) -> Path:
    """Write rejected rows to CSV for auditing."""
    path.parent.mkdir(parents=True, exist_ok=True)
    rejected.to_csv(path, index=False)
    logger.info("Rejected rows written to %s", path)
    return path
