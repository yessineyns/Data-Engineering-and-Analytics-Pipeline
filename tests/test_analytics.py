"""Check the SQL KPIs against the same numbers computed independently in Pandas.

Two independent implementations agreeing is strong evidence both are right.
The database tests are skipped when PostgreSQL is not available.
"""

from datetime import date

import pytest

from pipeline.analytics import QUERIES, load_query, run_query
from pipeline.clean import clean
from pipeline.db import DatabaseConnectionError, check_connection, get_engine
from pipeline.load import load
from pipeline.transform import transform


def test_every_query_file_exists():
    for name in QUERIES:
        assert "SELECT" in load_query(name)


def test_unknown_query_is_rejected():
    with pytest.raises(ValueError, match="Unknown query"):
        load_query("drop_everything")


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
def loaded(engine, raw_df):
    cleaned = clean(raw_df).clean
    load(transform(cleaned), engine)
    return cleaned


@pytest.mark.integration
def test_kpi_summary_matches_pandas(engine, loaded):
    kpi = run_query(engine, "kpi_summary").iloc[0]

    sales = loaded[~loaded["is_cancellation"]]
    assert float(kpi["gross_revenue"]) == pytest.approx(sales["line_total"].sum())
    assert float(kpi["net_revenue"]) == pytest.approx(loaded["line_total"].sum())
    assert kpi["orders"] == sales["invoice_no"].nunique()
    assert kpi["customers"] == sales.loc[sales["customer_id"] != "UNKNOWN", "customer_id"].nunique()
    expected_aov = round(sales["line_total"].sum() / sales["invoice_no"].nunique(), 2)
    assert float(kpi["avg_order_value"]) == pytest.approx(expected_aov)


@pytest.mark.integration
def test_country_filter(engine, loaded):
    kpi = run_query(engine, "kpi_summary", countries=["France"]).iloc[0]

    france = loaded[loaded["country"] == "France"]
    assert float(kpi["net_revenue"]) == pytest.approx(france["line_total"].sum())


@pytest.mark.integration
def test_date_filter(engine, loaded):
    kpi = run_query(
        engine, "kpi_summary", start_date=date(2010, 1, 1), end_date=date(2010, 12, 31)
    ).iloc[0]

    in_2010 = loaded[loaded["invoice_ts"].dt.year == 2010]
    assert float(kpi["net_revenue"]) == pytest.approx(in_2010["line_total"].sum())


@pytest.mark.integration
def test_monthly_revenue_and_growth(engine, loaded):
    monthly = run_query(engine, "monthly_revenue")

    assert [str(m) for m in monthly["month"]] == ["2009-12-01", "2010-01-01"]
    dec, jan = (float(v) for v in monthly["net_revenue"])
    expected_growth = round(100 * (jan - dec) / dec, 2)
    assert float(monthly["mom_growth_pct"].iloc[1]) == pytest.approx(expected_growth)


@pytest.mark.integration
def test_top_products_ranked_by_revenue(engine, loaded):
    top = run_query(engine, "top_products", limit=2)

    assert len(top) == 2
    assert list(top["revenue_rank"]) == [1, 2]
    assert top["net_revenue"].is_monotonic_decreasing


@pytest.mark.integration
def test_country_shares_sum_to_100(engine, loaded):
    by_country = run_query(engine, "revenue_by_country")

    assert float(by_country["revenue_share_pct"].sum()) == pytest.approx(100, abs=0.05)


@pytest.mark.integration
def test_retention_month_zero_is_100_percent(engine, loaded):
    retention = run_query(engine, "customer_retention")

    month_zero = retention[retention["months_since_first"] == 0]
    assert (month_zero["retention_pct"] == 100).all()
