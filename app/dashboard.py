"""Interactive Executive Dashboard (Streamlit + Plotly + DuckDB Gold Warehouse).

Follows the Martini Glass progression (Executive Overview -> Statistical Drivers ->
Customer CLV & Self-Service Audit) with 60-30-10 color discipline & Okabe-Ito palette.

Author: Bùi Nhất Phong (bnphongdata)
"""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DUCKDB_PATH = PROJECT_ROOT / "data" / "retail_warehouse.duckdb"
SUMMARY_PATH = PROJECT_ROOT / "reports" / "outputs" / "analytics_summary.json"
AUDIT_PATH = PROJECT_ROOT / "reports" / "outputs" / "data_quality_audit.json"

OKABE_ITO = ["#1B365D", "#0072B2", "#D55E00", "#009E73", "#E69F00", "#56B4E9", "#CC79A7"]

st.set_page_config(
    page_title="Retail Transactional Executive BI | Bùi Nhất Phong",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .stApp { background-color: #F8FAFC; color: #0F172A; }
    .hero-banner {
        background: #1B365D; color: #FFFFFF; padding: 16px 22px;
        border-radius: 8px; margin-bottom: 16px;
    }
    .kpi-card {
        background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 8px;
        padding: 14px 16px; box-shadow: 0 1px 2px rgba(15,23,42,0.04);
    }
    .kpi-label { font-size: 12px; color: #64748B; text-transform: uppercase; letter-spacing: 0.04em; }
    .kpi-value { font-size: 26px; font-weight: 700; color: #0F172A; margin: 4px 0; }
    .kpi-delta { font-size: 12px; color: #475569; }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_data(ttl=3600)
def load_warehouse_frames() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict, dict]:
    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    try:
        fact = con.execute(
            """
            SELECT
                f.tx_row_sk,
                d.year_month,
                d.days_in_month,
                f.tx_date,
                f.customer_sk,
                f.customer_segment_at_tx AS customer_segment,
                f.income_tier_at_tx AS income_tier,
                p.product_category,
                p.brand_clean,
                p.product_type,
                p.product_name,
                g.country_clean AS country,
                o.shipping_method,
                o.payment_method,
                o.order_status,
                f.quantity,
                f.total_amount,
                f.rating,
                f.feedback,
                f.is_fulfilled,
                f.is_pending_backlog,
                f.is_bad_feedback
            FROM fact_transactions f
            JOIN dim_date d ON f.date_sk = d.date_sk
            JOIN dim_product p ON f.product_sk = p.product_sk
            JOIN dim_geography g ON f.geography_sk = g.geography_sk
            JOIN dim_channel_ops o ON f.channel_ops_sk = o.channel_ops_sk
            """
        ).df()
        rfm = con.execute("SELECT * FROM mart_customer_rfm_clv;").df()
        pareto = con.execute("SELECT * FROM mart_abc_pareto;").df()
    finally:
        con.close()

    summary = json.loads(SUMMARY_PATH.read_text(encoding="utf-8")) if SUMMARY_PATH.exists() else {}
    audit = json.loads(AUDIT_PATH.read_text(encoding="utf-8")) if AUDIT_PATH.exists() else {}
    return fact, rfm, pareto, summary, audit


if not DUCKDB_PATH.exists():
    st.error("Warehouse not found. Run `uv run python -m retail_analytics.run_all` first.")
    st.stop()

fact_df, rfm_df, pareto_df, summary, audit = load_warehouse_frames()

# Sidebar Filters (Martini Glass Global Controls)
st.sidebar.title("Executive Controls")
st.sidebar.caption("Author: Bùi Nhất Phong (bnphongdata)")
countries = sorted([c for c in fact_df["country"].dropna().unique() if c != "Unknown"])
sel_countries = st.sidebar.multiselect("Country", countries, default=countries)
categories = sorted([c for c in fact_df["product_category"].dropna().unique() if c != "Unknown"])
sel_cats = st.sidebar.multiselect("Product Category", categories, default=categories)
segments = sorted([c for c in fact_df["customer_segment"].dropna().unique() if c != "Unknown"])
sel_segs = st.sidebar.multiselect("Customer Segment", segments, default=segments)

filtered = fact_df[
    fact_df["country"].isin(sel_countries)
    & fact_df["product_category"].isin(sel_cats)
    & fact_df["customer_segment"].isin(sel_segs)
]

# Top BLUF Hero Banner
st.markdown(
    """
    <div class="hero-banner">
        <div style="font-size:12px; opacity:0.85; text-transform:uppercase;">
            Retail Transactional Executive Intelligence • 2023-03 to 2024-02
        </div>
        <div style="font-size:20px; font-weight:700; margin-top:4px;">
            $413.0M Gross Order Value is steady after trading-day normalization, while $67.0M (16.2%)
            is trapped in Pending backlog and Regular-tier CX trails Premium by 7.4 pp.
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

# BAN Strip (5 KPI Cards)
tot_gov = filtered["total_amount"].sum()
fulfilled = filtered.loc[filtered["is_fulfilled"], "total_amount"].sum()
pending = filtered.loc[filtered["is_pending_backlog"], "total_amount"].sum()
med_aov = filtered["total_amount"].median()
fb_sub = filtered[filtered["feedback"] != "Unknown"]
bad_rate = fb_sub["is_bad_feedback"].mean() if len(fb_sub) else 0.0

cols = st.columns(5)
bans = [
    ("Gross Order Value (GOV)", f"${tot_gov/1e6:,.2f}M", f"{len(filtered):,} valid orders"),
    ("Fulfilled Revenue", f"${fulfilled/1e6:,.2f}M", f"{(fulfilled/tot_gov*100 if tot_gov else 0):.1f}% realization"),
    ("Pending Backlog", f"${pending/1e6:,.2f}M", f"{(pending/tot_gov*100 if tot_gov else 0):.1f}% operational trap"),
    ("Median Order Value", f"${med_aov:,.2f}", f"Mean ${filtered['total_amount'].mean():,.2f} (right-skew)"),
    ("Bad Feedback Rate", f"{bad_rate*100:.2f}%", f"Avg Rating {filtered['rating'].mean():.2f} / 5.0"),
]
for col, (lbl, val, delta) in zip(cols, bans, strict=True):
    col.markdown(
        f"""
        <div class="kpi-card">
            <div class="kpi-label">{lbl}</div>
            <div class="kpi-value">{val}</div>
            <div class="kpi-delta">{delta}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

st.write("")
tab1, tab2, tab3 = st.tabs([
    "1. Commercial Overview & Run-Rate",
    "2. CX Drivers & Mix-Shift Forensics",
    "3. RFM, Probabilistic CLV & SKU Audit",
])

with tab1:
    c1, c2 = st.columns(2)
    monthly = (
        filtered[filtered["year_month"] != "Unknown"]
        .groupby("year_month", as_index=False)
        .agg(
            gov=("total_amount", "sum"),
            days=("days_in_month", "max"),
            orders=("tx_row_sk", "count"),
        )
        .sort_values("year_month")
    )
    monthly["daily_run_rate"] = monthly["gov"] / monthly["days"]
    fig_ts = go.Figure()
    fig_ts.add_trace(
        go.Bar(
            x=monthly["year_month"],
            y=monthly["gov"] / 1e6,
            name="Monthly GOV ($M)",
            marker_color="#CBD5E1",
        )
    )
    fig_ts.add_trace(
        go.Scatter(
            x=monthly["year_month"],
            y=monthly["daily_run_rate"] / 1e3,
            name="Daily Run Rate ($K/day)",
            yaxis="y2",
            line=dict(color="#1B365D", width=3),
            mode="lines+markers",
        )
    )
    fig_ts.update_layout(
        title="Trading-Day Normalized Daily Run Rate Eliminates Feb-2024 Calendar Dip",
        yaxis=dict(title="Monthly GOV ($M)", rangemode="tozero"),
        yaxis2=dict(title="Daily Run Rate ($K/day)", overlaying="y", side="right"),
        template="plotly_white",
        legend=dict(orientation="h", y=1.12),
    )
    c1.plotly_chart(fig_ts, use_container_width=True)

    status_df = (
        filtered.groupby("order_status", as_index=False)
        .agg(gov=("total_amount", "sum"), bad_rate=("is_bad_feedback", "mean"))
        .sort_values("gov", ascending=True)
    )
    fig_st = px.bar(
        status_df,
        y="order_status",
        x=status_df["gov"] / 1e6,
        orientation="h",
        text_auto=".2f",
        color="order_status",
        color_discrete_map={
            "Delivered": "#0072B2",
            "Shipped": "#56B4E9",
            "Processing": "#E69F00",
            "Pending": "#D55E00",
            "Unknown": "#94A3B8",
        },
        title="Order Status Revenue Split: Pending & Processing Hold 35% of GOV",
    )
    fig_st.update_layout(showlegend=False, xaxis_title="GOV ($M)", yaxis_title="", template="plotly_white")
    c2.plotly_chart(fig_st, use_container_width=True)

with tab2:
    c1, c2 = st.columns(2)
    seg_fb = (
        fb_sub.groupby("customer_segment", as_index=False)
        .agg(bad_rate=("is_bad_feedback", "mean"), orders=("tx_row_sk", "count"))
        .sort_values("bad_rate", ascending=False)
    )
    fig_seg = px.bar(
        seg_fb,
        x="customer_segment",
        y=seg_fb["bad_rate"] * 100,
        color="customer_segment",
        color_discrete_map={"Regular": "#D55E00", "New": "#E69F00", "Premium": "#0072B2"},
        title="Regular Segment Suffers Nearly 2x Bad Feedback Rate vs. Premium",
    )
    fig_seg.update_layout(showlegend=False, yaxis_title="Bad Feedback Rate (%)", template="plotly_white")
    c1.plotly_chart(fig_seg, use_container_width=True)

    geo_fb = (
        fb_sub.groupby("country", as_index=False)
        .agg(bad_rate=("is_bad_feedback", "mean"), gov=("total_amount", "sum"))
        .sort_values("bad_rate", ascending=False)
    )
    fig_geo = px.bar(
        geo_fb,
        x="country",
        y=geo_fb["bad_rate"] * 100,
        color="country",
        color_discrete_sequence=OKABE_ITO,
        title="USA Leads Revenue ($129.7M) Yet Posts Highest Bad Feedback Rate",
    )
    fig_geo.update_layout(showlegend=False, yaxis_title="Bad Feedback Rate (%)", template="plotly_white")
    c2.plotly_chart(fig_geo, use_container_width=True)

with tab3:
    c1, c2 = st.columns(2)
    rfm_summary = (
        rfm_df.groupby("rfm_cluster_label", as_index=False)
        .agg(
            customers=("customer_id", "count"),
            total_gov=("lifetime_gov", "sum"),
            clv_365d=("clv_365d_predicted", "sum"),
            avg_p_alive=("p_alive", "mean"),
        )
        .sort_values("total_gov", ascending=False)
    )
    fig_rfm = px.bar(
        rfm_summary,
        x="rfm_cluster_label",
        y=rfm_summary["clv_365d"] / 1e6,
        color="rfm_cluster_label",
        color_discrete_sequence=OKABE_ITO,
        title="BG/NBD + Gamma-Gamma Expected 365-Day CLV ($M) by K-Means Cluster",
    )
    fig_rfm.update_layout(showlegend=False, yaxis_title="Expected 365d CLV ($M)", template="plotly_white")
    c1.plotly_chart(fig_rfm, use_container_width=True)

    top_skus = pareto_df.head(15).sort_values("product_gov", ascending=True)
    fig_sku = px.bar(
        top_skus,
        y="product_name",
        x=top_skus["product_gov"] / 1e6,
        orientation="h",
        color="abc_class",
        color_discrete_map={"A": "#1B365D", "B": "#56B4E9", "C": "#94A3B8"},
        title="Top 15 Products by Gross Order Value ($M)",
    )
    fig_sku.update_layout(xaxis_title="Product GOV ($M)", yaxis_title="", template="plotly_white")
    c2.plotly_chart(fig_sku, use_container_width=True)

    st.subheader("Top 20 Products — Actionable ABC Pareto & Quality Audit Table")
    st.dataframe(pareto_df.head(20), use_container_width=True)
