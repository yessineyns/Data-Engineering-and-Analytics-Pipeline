"""Streamlit dashboard for the retail sales warehouse.

Run with:  streamlit run dashboard/app.py

The dashboard never computes KPIs itself: it runs the SQL files in
sql/analytics/ with the selected filters and only draws the results.
"""

import sys
from datetime import timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

# Make the project root importable when Streamlit runs this file directly.
sys.path.append(str(Path(__file__).resolve().parent.parent))

from dashboard import charts  # noqa: E402
from pipeline.analytics import get_filter_options, get_last_run, run_query  # noqa: E402
from pipeline.db import DatabaseConnectionError, check_connection, get_engine  # noqa: E402

st.set_page_config(page_title="Retail Sales Analytics", page_icon="📊", layout="wide")


# --- Data access (cached) ----------------------------------------------------


@st.cache_resource
def engine():
    """One database engine (connection pool) for the whole app."""
    return get_engine()


@st.cache_data(ttl=600, show_spinner=False)
def query(name: str, start, end, countries: tuple, limit: int = 10) -> pd.DataFrame:
    """Run an analytics query. Results are cached for 10 minutes per filter combination.

    `countries` is a tuple (not a list) because cache keys must be hashable.
    """
    return run_query(engine(), name, start, end, list(countries), limit)


@st.cache_data(ttl=600, show_spinner=False)
def filter_options() -> dict:
    return get_filter_options(engine())


@st.cache_data(ttl=60, show_spinner=False)
def last_run() -> dict | None:
    return get_last_run(engine())


def fmt_money(value) -> str:
    return f"£{float(value):,.0f}"


def pct_change(current, previous) -> str | None:
    """Delta text for st.metric, or None when there is no previous value to compare."""
    if previous is None or pd.isna(previous) or float(previous) == 0:
        return None
    return f"{100 * (float(current) - float(previous)) / abs(float(previous)):+.1f}%"


# --- Startup checks -----------------------------------------------------------

try:
    check_connection(engine())
    options = filter_options()
except DatabaseConnectionError as exc:
    st.error(str(exc))
    st.stop()
except Exception:
    st.error(
        "The warehouse tables were not found. Run the pipeline first:  `python -m pipeline.run`"
    )
    st.stop()

# --- Sidebar filters -----------------------------------------------------------

st.sidebar.header("Filters")
date_range = st.sidebar.date_input(
    "Date range",
    value=(options["min_date"], options["max_date"]),
    min_value=options["min_date"],
    max_value=options["max_date"],
)
if not isinstance(date_range, tuple) or len(date_range) != 2:
    st.info("Pick an end date to apply the date filter.")
    st.stop()
start_date, end_date = date_range

selected_countries = st.sidebar.multiselect(
    "Countries", options["countries"], placeholder="All countries"
)
countries = tuple(selected_countries)
measure = st.sidebar.radio(
    "Revenue measure",
    ["net_revenue", "gross_revenue"],
    format_func=lambda m: "Net (after cancellations)" if m == "net_revenue" else "Gross",
)
top_n = st.sidebar.slider("Products to show", min_value=5, max_value=25, value=10)

# --- Header and KPI cards ---------------------------------------------------------

st.title("Retail Sales Analytics")
st.caption(
    f"UK online gift retailer · {start_date:%d %b %Y} to {end_date:%d %b %Y} · "
    + (", ".join(countries) if countries else "all countries")
)

kpi = query("kpi_summary", start_date, end_date, countries).iloc[0]
if pd.isna(kpi["orders"]) or int(kpi["orders"]) == 0:
    st.warning("No sales match these filters.")
    st.stop()

# Compare with the previous period of the same length (e.g. this 90 days vs the 90 before).
period = end_date - start_date + timedelta(days=1)
prev_start, prev_end = start_date - period, start_date - timedelta(days=1)
prev = None
if prev_start >= options["min_date"]:
    prev = query("kpi_summary", prev_start, prev_end, countries).iloc[0]


def prev_value(column):
    return None if prev is None else prev[column]


cols = st.columns(5)
cols[0].metric(
    "Net revenue",
    fmt_money(kpi["net_revenue"]),
    pct_change(kpi["net_revenue"], prev_value("net_revenue")),
)
cols[1].metric("Orders", f"{int(kpi['orders']):,}", pct_change(kpi["orders"], prev_value("orders")))
cols[2].metric(
    "Customers", f"{int(kpi['customers']):,}", pct_change(kpi["customers"], prev_value("customers"))
)
cols[3].metric(
    "Avg order value",
    fmt_money(kpi["avg_order_value"]),
    pct_change(kpi["avg_order_value"], prev_value("avg_order_value")),
)
cols[4].metric(
    "Cancellation rate",
    f"{float(kpi['cancellation_rate_pct']):.1f}%",
    pct_change(kpi["cancellation_rate_pct"], prev_value("cancellation_rate_pct")),
    delta_color="inverse",  # a rising cancellation rate is bad, so show it in red
)
if prev is None:
    st.caption("Change vs previous period is shown when a full earlier period of data exists.")

# --- Charts ----------------------------------------------------------------------

tab_sales, tab_customers, tab_quality = st.tabs(["Sales", "Customers", "Data quality"])

with tab_sales:
    monthly = query("monthly_revenue", start_date, end_date, countries)
    st.plotly_chart(charts.monthly_revenue_chart(monthly, measure), width="stretch")
    if (end_date + timedelta(days=1)).day != 1:
        st.caption(f"The last month is partial: the selected range ends on {end_date:%d %b %Y}.")

    left, right = st.columns(2)
    with left:
        top = query("top_products", start_date, end_date, countries, top_n)
        st.plotly_chart(charts.top_products_chart(top), width="stretch")
    with right:
        by_country = query("revenue_by_country", start_date, end_date, countries)
        st.plotly_chart(charts.country_chart(by_country), width="stretch")

    st.plotly_chart(
        charts.weekday_hour_heatmap(
            query("sales_by_weekday_hour", start_date, end_date, countries)
        ),
        width="stretch",
    )

    with st.expander("Monthly figures as a table"):
        st.dataframe(monthly, width="stretch", hide_index=True)
        st.download_button(
            "Download CSV", monthly.to_csv(index=False), "monthly_revenue.csv", "text/csv"
        )

with tab_customers:
    retention = query("customer_retention", start_date, end_date, countries)
    if retention.empty:
        st.info("Not enough customer history for the selected countries.")
    else:
        st.plotly_chart(charts.retention_heatmap(retention), width="stretch")
        st.caption(
            "Each row is a group of customers who first bought in that month. A cell shows "
            "the share of that group who bought again N months later. "
            "This view uses each cohort's full history, so the date filter does not apply."
        )

with tab_quality:
    run = last_run()
    if run is None:
        st.info("No successful pipeline run recorded yet.")
    else:
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Last pipeline run", f"{run['finished_at']:%d %b %Y}")
        c2.metric("Rows extracted", f"{run['rows_extracted']:,}")
        c3.metric("Rows loaded", f"{run['rows_loaded']:,}")
        c4.metric("Rows rejected", f"{run['rows_rejected']:,}")
        if run["rejected_by_reason"]:
            st.plotly_chart(charts.rejected_rows_chart(run["rejected_by_reason"]), width="stretch")
        st.caption(
            f"Run #{run['run_id']} finished at {run['finished_at']:%H:%M}. "
            "Every rejected row is saved to data/rejected/rejected_rows.csv for auditing."
        )
