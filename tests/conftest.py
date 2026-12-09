"""Shared test fixtures.

`raw_df` is a tiny hand-made copy of the raw data that contains one
example of every problem the cleaning step must handle, so each rule
can be tested in isolation and the expected results are easy to reason about.
"""

import pandas as pd
import pytest

RAW_COLUMNS = [
    "Invoice", "StockCode", "Description", "Quantity",
    "InvoiceDate", "Price", "Customer ID", "Country",
]  # fmt: skip

# fmt: off
RAW_ROWS = [
    # 0: normal sale
    ("489434", "85048", "glass ball  ", "12", "2009-12-01 07:45:00", "6.95", "13085.0", "United Kingdom"),  # noqa: E501
    # 1: exact duplicate of row 0
    ("489434", "85048", "glass ball  ", "12", "2009-12-01 07:45:00", "6.95", "13085.0", "United Kingdom"),  # noqa: E501
    # 2: guest order (no customer id)
    ("489435", "22087", "PAPER BUNTING", "6", "2009-12-01 08:00:00", "2.95", None, "France"),
    # 3: cancellation (negative quantity, invoice starts with C)
    ("C489449", "22087", "PAPER BUNTING", "-6", "2009-12-01 10:33:00", "2.95", "16321.0", "Australia"),  # noqa: E501
    # 4: zero price -> rejected
    ("489436", "22088", "FREE GIFT", "1", "2009-12-01 09:00:00", "0.0", "13085.0", "United Kingdom"),  # noqa: E501
    # 5: negative quantity but NOT a cancellation -> rejected (stock adjustment)
    ("489437", "22089", None, "-20", "2009-12-01 09:10:00", "1.00", None, "United Kingdom"),
    # 6: postage line, not a product -> rejected
    ("489438", "POST", "POSTAGE", "1", "2009-12-01 09:20:00", "18.00", "12345.0", "Germany"),
    # 7: missing description, filled from another row with the same stock code
    ("489439", "85048", None, "3", "2009-12-02 11:00:00", "6.95", "13085.0", "United Kingdom"),
    # 8: unparseable date -> rejected
    ("489440", "22087", "PAPER BUNTING", "2", "not a date", "2.95", "13085.0", "United Kingdom"),
    # 9: country alias, lower-case stock code, extra spaces
    ("489441", " 85123a ", "WHITE HANGING HEART", "4", "2010-01-05 12:00:00", "2.55", "17850", "EIRE"),  # noqa: E501
]
# fmt: on


@pytest.fixture
def raw_df() -> pd.DataFrame:
    return pd.DataFrame(RAW_ROWS, columns=RAW_COLUMNS, dtype="object")
