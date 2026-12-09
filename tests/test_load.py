"""Integration tests: load the fixture into a real PostgreSQL test database.

They are skipped automatically when no database is reachable, so the
unit tests still run anywhere. Start the database with `docker compose up -d`.
"""

import pytest
from sqlalchemy import text

from pipeline.clean import clean
from pipeline.db import DatabaseConnectionError, check_connection, get_engine
from pipeline.load import load
from pipeline.transform import transform

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def engine():
    engine = get_engine(test=True)
    try:
        check_connection(engine)
    except DatabaseConnectionError:
        pytest.skip("PostgreSQL test database is not available")
    yield engine
    engine.dispose()


@pytest.fixture
def tables(raw_df):
    return transform(clean(raw_df).clean)


def _count(engine, table):
    with engine.connect() as conn:
        return conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one()


def test_load_writes_every_table(engine, tables):
    counts = load(tables, engine)

    for name, df in tables.items():
        assert counts[name] == len(df)
        assert _count(engine, name) == len(df)


def test_load_is_idempotent(engine, tables):
    load(tables, engine)
    load(tables, engine)

    assert _count(engine, "fact_sales") == len(tables["fact_sales"])


def test_view_joins_dimensions(engine, tables):
    load(tables, engine)

    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT country, customer_id FROM v_sales WHERE invoice_no = '489441'")
        ).one()
    assert row.country == "Ireland"
    assert row.customer_id == "17850"


def test_failed_load_rolls_back(engine, tables):
    load(tables, engine)
    broken = dict(tables)
    bad_fact = tables["fact_sales"].copy()
    bad_fact.loc[0, "product_key"] = 999_999  # violates the foreign key
    broken["fact_sales"] = bad_fact

    with pytest.raises(Exception):  # noqa: B017 - any database error is fine here
        load(broken, engine)

    # The previous, valid data is still there.
    assert _count(engine, "fact_sales") == len(tables["fact_sales"])
