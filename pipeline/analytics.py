"""Run the analytical SQL queries in sql/analytics/ and return DataFrames.

The KPI logic lives in plain .sql files: analysts can read and change it
without touching Python, and the same queries feed the dashboard, the
tests and the command-line summary below.

Filters are always passed as bound parameters (`:start_date`), never
pasted into the SQL string. The database driver sends values separately
from the query text, which prevents SQL injection.
"""

import logging
from datetime import date
from functools import cache

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import ProgrammingError

from pipeline import config

logger = logging.getLogger(__name__)

QUERIES = [
    "kpi_summary",
    "monthly_revenue",
    "top_products",
    "revenue_by_country",
    "customer_retention",
    "sales_by_weekday_hour",
]


@cache
def load_query(name: str) -> str:
    """Read sql/analytics/<name>.sql (cached after the first read)."""
    if name not in QUERIES:
        raise ValueError(f"Unknown query '{name}'. Available: {', '.join(QUERIES)}")
    return (config.ANALYTICS_SQL_DIR / f"{name}.sql").read_text()


def run_query(
    engine: Engine,
    name: str,
    start_date: date = date(1900, 1, 1),
    end_date: date = date(2100, 1, 1),
    countries: list[str] | None = None,
    limit: int = 10,
) -> pd.DataFrame:
    """Run a named analytics query with the dashboard's filters.

    countries=None (or an empty list) means "all countries".
    """
    params = {
        "start_date": start_date,
        "end_date": end_date,
        "countries": list(countries) if countries else None,
        "limit": limit,
    }
    with engine.connect() as conn:
        return pd.read_sql(text(load_query(name)), conn, params=params)


def get_filter_options(engine: Engine) -> dict:
    """Values for the dashboard filters: date range and list of countries."""
    with engine.connect() as conn:
        min_date, max_date = conn.execute(
            text("SELECT MIN(full_date), MAX(full_date) FROM v_sales")
        ).one()
        countries = conn.execute(
            text("SELECT country_name FROM dim_country ORDER BY country_name")
        ).scalars()
        return {"min_date": min_date, "max_date": max_date, "countries": list(countries)}


def get_last_run(engine: Engine) -> dict | None:
    """Most recent successful pipeline run, for the dashboard's data quality panel.

    Returns None if there is no run yet, or the log table does not exist.
    """
    sql = text(
        "SELECT run_id, started_at, finished_at, rows_extracted, rows_loaded, "
        "rows_rejected, rejected_by_reason FROM etl_run_log "
        "WHERE status = 'success' ORDER BY run_id DESC LIMIT 1"
    )
    try:
        with engine.connect() as conn:
            row = conn.execute(sql).mappings().first()
    except ProgrammingError:  # etl_run_log not created yet
        return None
    return dict(row) if row else None


if __name__ == "__main__":
    # Quick look at the KPIs from the command line: python -m pipeline.analytics
    from pipeline.db import get_engine

    pd.set_option("display.width", 140)
    eng = get_engine()
    print("\n=== KPI summary (all data) ===")
    print(run_query(eng, "kpi_summary").T.to_string(header=False))
    print("\n=== Top 5 products ===")
    print(run_query(eng, "top_products", limit=5).to_string(index=False))
    print("\n=== Top 5 countries ===")
    print(run_query(eng, "revenue_by_country").head().to_string(index=False))
