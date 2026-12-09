"""Plotly figure builders for the dashboard.

Each function takes a query result (DataFrame) and returns a figure. Keeping
charts separate from the Streamlit layout makes them easy to test and reuse.

Style rules used throughout:
* one accent colour for single-series charts, a light-to-dark single-hue
  scale for heatmaps (darker = more)
* one y-axis per chart (no dual axes), light grid, hover tooltips on every mark
"""

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

ACCENT = "#257de0"
SEQUENTIAL = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
FONT = dict(family="Inter, Segoe UI, sans-serif", size=13, color="#191919")


def _style(fig: go.Figure, title: str, height: int = 380) -> go.Figure:
    fig.update_layout(
        title=dict(text=title, x=0, font=dict(size=16)),
        template="plotly_white",
        font=FONT,
        height=height,
        margin=dict(l=10, r=10, t=50, b=10),
        hoverlabel=dict(bgcolor="white", font_size=13),
        showlegend=False,
    )
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="#ececec", zeroline=False)
    return fig


def monthly_revenue_chart(df: pd.DataFrame, measure: str = "net_revenue") -> go.Figure:
    label = "Net revenue" if measure == "net_revenue" else "Gross revenue"
    data = df.assign(month=pd.to_datetime(df["month"]))
    fig = go.Figure(
        go.Scatter(
            x=data["month"],
            y=data[measure],
            mode="lines+markers",
            line=dict(color=ACCENT, width=2),
            marker=dict(size=8, color=ACCENT, line=dict(color="white", width=2)),
            customdata=data[["orders", "mom_growth_pct"]].fillna(0),
            hovertemplate=(
                "<b>%{x|%B %Y}</b><br>" + label + ": £%{y:,.0f}<br>Orders: %{customdata[0]:,}"
                "<br>Change vs previous month: %{customdata[1]:+.1f}%<extra></extra>"
            ),
        )
    )
    fig.update_yaxes(tickprefix="£", tickformat="~s", rangemode="tozero")
    fig.update_xaxes(dtick="M2", tickformat="%b\n%Y")
    return _style(fig, f"{label} by month")


def top_products_chart(df: pd.DataFrame) -> go.Figure:
    data = df.sort_values("net_revenue")  # largest bar on top
    fig = px.bar(
        data,
        x="net_revenue",
        y="description",
        orientation="h",
        custom_data=["stock_code", "net_units"],
    )
    fig.update_traces(
        marker_color=ACCENT,
        hovertemplate=(
            "<b>%{y}</b><br>Stock code: %{customdata[0]}<br>"
            "Net revenue: £%{x:,.0f}<br>Units: %{customdata[1]:,}<extra></extra>"
        ),
    )
    fig.update_layout(bargap=0.35)
    fig.update_xaxes(tickprefix="£", tickformat="~s", title=None, gridcolor="#ececec")
    fig.update_yaxes(title=None, gridcolor="rgba(0,0,0,0)")
    return _style(fig, "Top products by net revenue", height=420)


def country_chart(df: pd.DataFrame, top_n: int = 10) -> go.Figure:
    data = df.head(top_n).sort_values("net_revenue")
    fig = px.bar(
        data,
        x="net_revenue",
        y="country",
        orientation="h",
        custom_data=["revenue_share_pct", "customers"],
    )
    fig.update_traces(
        marker_color=ACCENT,
        hovertemplate=(
            "<b>%{y}</b><br>Net revenue: £%{x:,.0f}<br>"
            "Share of total: %{customdata[0]:.1f}%<br>Customers: %{customdata[1]:,}"
            "<extra></extra>"
        ),
    )
    fig.update_layout(bargap=0.35)
    fig.update_xaxes(tickprefix="£", tickformat="~s", title=None, gridcolor="#ececec")
    fig.update_yaxes(title=None, gridcolor="rgba(0,0,0,0)")
    return _style(fig, f"Top {min(top_n, len(df))} countries by net revenue", height=420)


def retention_heatmap(df: pd.DataFrame, max_months: int = 12) -> go.Figure:
    data = df[df["months_since_first"] <= max_months].copy()
    data["cohort"] = pd.to_datetime(data["cohort_month"]).dt.strftime("%b %Y")
    order = data.drop_duplicates("cohort_month").sort_values("cohort_month")["cohort"]
    matrix = data.pivot(index="cohort", columns="months_since_first", values="retention_pct")
    matrix = matrix.reindex(order)
    fig = go.Figure(
        go.Heatmap(
            z=matrix.values,
            x=matrix.columns,
            y=matrix.index,
            colorscale=SEQUENTIAL,
            zmin=0,
            zmax=60,  # month 0 is always 100%; capping keeps later months readable
            xgap=2,
            ygap=2,
            colorbar=dict(title="% active", ticksuffix="%"),
            hovertemplate=(
                "Cohort %{y}<br>Month %{x} after first purchase<br>"
                "%{z:.1f}% still buying<extra></extra>"
            ),
        )
    )
    fig.update_xaxes(title="Months since first purchase", dtick=1)
    fig.update_yaxes(title=None, autorange="reversed")
    return _style(fig, "Customer retention by monthly cohort", height=560)


def weekday_hour_heatmap(df: pd.DataFrame) -> go.Figure:
    days = df.drop_duplicates("day_of_week").sort_values("day_of_week")["day_name"].str.strip()
    matrix = df.assign(day_name=df["day_name"].str.strip()).pivot(
        index="day_name", columns="hour", values="orders"
    )
    matrix = matrix.reindex(days)  # empty cells = no orders (the shop was closed)
    fig = go.Figure(
        go.Heatmap(
            z=matrix.values,
            x=[f"{h:02d}:00" for h in matrix.columns],
            y=matrix.index,
            colorscale=SEQUENTIAL,
            xgap=2,
            ygap=2,
            colorbar=dict(title="Orders"),
            hovertemplate="%{y} %{x}<br>%{z:,} orders<extra></extra>",
        )
    )
    fig.update_yaxes(autorange="reversed")
    return _style(fig, "When orders are placed (weekday by hour)", height=360)


def rejected_rows_chart(rejected_by_reason: dict) -> go.Figure:
    labels = {
        "duplicate": "Exact duplicate",
        "non_product_code": "Postage, fees, adjustments",
        "non_positive_price": "Zero or negative price",
        "invalid_quantity": "Invalid quantity",
        "missing_description": "Missing description",
        "unparseable_value": "Unparseable value",
    }
    data = pd.DataFrame(
        {
            "reason": [labels.get(k, k) for k in rejected_by_reason],
            "rows": rejected_by_reason.values(),
        }
    ).sort_values("rows")
    fig = px.bar(data, x="rows", y="reason", orientation="h")
    fig.update_traces(marker_color=ACCENT, hovertemplate="%{y}: %{x:,} rows<extra></extra>")
    fig.update_layout(bargap=0.55)
    fig.update_xaxes(title=None, gridcolor="#ececec")
    fig.update_yaxes(title=None, gridcolor="rgba(0,0,0,0)")
    return _style(fig, "Rows removed during cleaning, by reason", height=280)
