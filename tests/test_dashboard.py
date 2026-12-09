"""Tests for the dashboard: chart builders (unit) and a full app run (integration)."""

from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import pytest

from dashboard import charts

APP_PATH = Path(__file__).resolve().parent.parent / "dashboard" / "app.py"


def test_monthly_revenue_chart():
    df = pd.DataFrame(
        {
            "month": ["2010-01-01", "2010-02-01"],
            "net_revenue": [100.0, 120.0],
            "gross_revenue": [110.0, 125.0],
            "orders": [5, 6],
            "mom_growth_pct": [None, 20.0],
        }
    )

    fig = charts.monthly_revenue_chart(df, "gross_revenue")

    assert isinstance(fig, go.Figure)
    assert list(fig.data[0].y) == [110.0, 125.0]
    assert "Gross revenue" in fig.layout.title.text


def test_top_products_chart_puts_largest_bar_on_top():
    df = pd.DataFrame(
        {
            "stock_code": ["A", "B"],
            "description": ["BIG", "SMALL"],
            "net_revenue": [500.0, 100.0],
            "net_units": [10, 2],
        }
    )

    fig = charts.top_products_chart(df)

    # Plotly draws horizontal bars bottom-up, so the largest must come last.
    assert list(fig.data[0].y) == ["SMALL", "BIG"]


def test_retention_heatmap_shape():
    df = pd.DataFrame(
        {
            "cohort_month": ["2010-01-01", "2010-01-01", "2010-02-01"],
            "months_since_first": [0, 1, 0],
            "retention_pct": [100.0, 40.0, 100.0],
        }
    )

    fig = charts.retention_heatmap(df)

    assert list(fig.data[0].y) == ["Jan 2010", "Feb 2010"]
    assert fig.data[0].z.shape == (2, 2)


def test_weekday_hour_heatmap_orders_days():
    df = pd.DataFrame(
        {
            "day_of_week": [3, 1],
            "day_name": ["Wednesday", "Monday"],
            "hour": [10, 10],
            "orders": [7, 3],
        }
    )

    fig = charts.weekday_hour_heatmap(df)

    assert list(fig.data[0].y) == ["Monday", "Wednesday"]


def test_rejected_rows_chart_uses_readable_labels():
    fig = charts.rejected_rows_chart({"duplicate": 10, "non_positive_price": 3})

    assert "Exact duplicate" in list(fig.data[0].y)


@pytest.mark.integration
def test_app_runs_without_errors():
    """Run the whole Streamlit script against the real warehouse, if it is loaded."""
    from streamlit.testing.v1 import AppTest

    from pipeline.db import DatabaseConnectionError, check_connection, get_engine

    try:
        check_connection(get_engine())
    except DatabaseConnectionError:
        pytest.skip("PostgreSQL is not available")

    at = AppTest.from_file(str(APP_PATH), default_timeout=60).run()

    if at.error:
        pytest.skip("Warehouse not loaded yet (run python -m pipeline.run)")
    assert not at.exception
    assert [m.label for m in at.metric][:5] == [
        "Net revenue",
        "Orders",
        "Customers",
        "Avg order value",
        "Cancellation rate",
    ]
