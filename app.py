"""TOMATO ADS INTELLIGENCE — Multi-Page Executive & Merchant Streamlit Dashboard."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from dotenv import load_dotenv

from src.ai_analyst import answer_question
from src.business_questions import run_all_business_questions
from src.database import build_database, get_connection
from src.incrementality import run_incrementality_analysis
from src.metrics import (
    get_attribution_sensitivity,
    get_campaign_performance,
    get_city_performance,
    get_executive_kpis,
    get_weekly_trends,
)
from src.reporting import generate_cfo_memo_pdf, generate_full_report_pdf
from src.root_cause import run_week21_investigation

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
REPORTS_DIR = PROJECT_ROOT / "reports"

TOMATO_RED = "#E23744"
TOMATO_DARK = "#1C1C1C"
SLATE_GRAY = "#5C6470"
TEAL_ACCENT = "#0E9F6E"
AMBER_ACCENT = "#D97706"
BLUE_ACCENT = "#2563EB"

st.set_page_config(
    page_title="Tomato Ads Intelligence",
    page_icon="🍅",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Custom SaaS styling
st.markdown(
    """
    <style>
    .main { background-color: #FFFFFF; }
    .block-container { padding-top: 1.2rem; padding-bottom: 2rem; max-width: 1400px; }
    .hero-banner {
        background: linear-gradient(90deg, #E23744 0%, #B81D2A 100%);
        padding: 1.1rem 1.5rem;
        border-radius: 10px;
        color: #FFFFFF;
        margin-bottom: 1rem;
        box-shadow: 0 2px 8px rgba(226, 55, 68, 0.18);
    }
    .hero-banner h1 { margin: 0; font-size: 1.65rem; font-weight: 800; letter-spacing: 0.3px; color: #FFFFFF; }
    .hero-banner p { margin: 0.25rem 0 0 0; font-size: 0.95rem; color: #FFE8EA; }
    .kpi-card {
        background: #F8F9FA;
        border: 1px solid #EAECEF;
        border-top: 3px solid #E23744;
        border-radius: 8px;
        padding: 0.75rem 0.9rem;
        margin-bottom: 0.6rem;
    }
    .kpi-card.teal { border-top-color: #0E9F6E; }
    .kpi-card.warn { border-top-color: #D97706; }
    .kpi-label { font-size: 0.73rem; font-weight: 700; color: #5C6470; text-transform: uppercase; letter-spacing: 0.4px; }
    .kpi-value { font-size: 1.38rem; font-weight: 800; color: #1C1C1C; margin: 0.15rem 0; }
    .kpi-sub { font-size: 0.74rem; color: #6B7280; }
    .verdict-box {
        background: #FDF2F3;
        border-left: 4px solid #E23744;
        padding: 0.85rem 1.1rem;
        border-radius: 6px;
        margin: 0.6rem 0 1rem 0;
        color: #1C1C1C;
    }
    .info-box {
        background: #F0F7FF;
        border-left: 4px solid #2563EB;
        padding: 0.85rem 1.1rem;
        border-radius: 6px;
        margin: 0.6rem 0 1rem 0;
        color: #1C1C1C;
    }
    .ok-box {
        background: #ECFDF5;
        border-left: 4px solid #0E9F6E;
        padding: 0.85rem 1.1rem;
        border-radius: 6px;
        margin: 0.6rem 0 1rem 0;
        color: #1C1C1C;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def fmt_inr(val: float) -> str:
    if abs(val) >= 1e7:
        return f"₹{val / 1e7:.2f} Cr"
    if abs(val) >= 1e5:
        return f"₹{val / 1e5:.2f} L"
    return f"₹{val:,.0f}"


def kpi_card(label: str, value: str, sub: str = "", tone: str = "default") -> str:
    cls = "kpi-card" if tone == "default" else f"kpi-card {tone}"
    return (
        f'<div class="{cls}">'
        f'<div class="kpi-label">{label}</div>'
        f'<div class="kpi-value">{value}</div>'
        f'<div class="kpi-sub">{sub}</div>'
        f"</div>"
    )


@st.cache_resource(show_spinner="Initializing Tomato Ads DuckDB warehouse (~12s on first launch)...")
def bootstrap_warehouse() -> bool:
    build_database(force_rebuild=False)
    return True


@st.cache_data(ttl=3600)
def load_filter_options() -> Dict[str, Any]:
    con = get_connection(read_only=True)
    try:
        cities = con.execute("SELECT city FROM dim_city ORDER BY is_early_cohort DESC, city").df()["city"].tolist()
        restaurants = con.execute(
            "SELECT restaurant_id, name, city, cuisine, rating, ever_ran_boost FROM dim_restaurant ORDER BY restaurant_id"
        ).df()
        campaigns = con.execute(
            "SELECT campaign_id, restaurant_id, city, objective FROM dim_campaign ORDER BY campaign_id"
        ).df()
        dates = con.execute("SELECT MIN(date_id) AS min_d, MAX(date_id) AS max_d FROM dim_date").fetchone()
    finally:
        con.close()
    return {
        "cities": cities,
        "restaurants": restaurants,
        "campaigns": campaigns,
        "min_date": pd.to_datetime(dates[0]).date(),
        "max_date": pd.to_datetime(dates[1]).date(),
    }


@st.cache_data(ttl=3600)
def load_causal_summary() -> Dict[str, Any]:
    p = PROCESSED_DIR / "incrementality_summary.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return run_incrementality_analysis(save_json=True)


@st.cache_data(ttl=3600)
def load_week21_summary() -> Dict[str, Any]:
    p = PROCESSED_DIR / "week21_summary.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return run_week21_investigation(save_json=True)


@st.cache_data(ttl=3600)
def load_quality_report() -> Dict[str, Any]:
    p = PROCESSED_DIR / "data_quality_report.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {}


@st.cache_data(ttl=3600)
def load_business_questions() -> pd.DataFrame:
    p = REPORTS_DIR / "business_questions.csv"
    if p.exists():
        return pd.read_csv(p)
    return run_all_business_questions(save_csv=True)


@st.cache_data(ttl=1800)
def cached_exec_kpis(
    start_date: str,
    end_date: str,
    cities: Tuple[str, ...],
    restaurant_ids: Tuple[str, ...],
    campaign_ids: Tuple[str, ...],
    iroas_factor: float,
    inc_orders_per_inr: float,
) -> Dict[str, Any]:
    return get_executive_kpis(
        start_date=start_date,
        end_date=end_date,
        cities=cities or None,
        restaurant_ids=restaurant_ids or None,
        campaign_ids=campaign_ids or None,
        iroas_factor=iroas_factor,
        inc_orders_per_inr=inc_orders_per_inr,
    )


@st.cache_data(ttl=1800)
def cached_weekly(
    start_date: str,
    end_date: str,
    cities: Tuple[str, ...],
    restaurant_ids: Tuple[str, ...],
    campaign_ids: Tuple[str, ...],
) -> pd.DataFrame:
    return get_weekly_trends(
        start_date=start_date,
        end_date=end_date,
        cities=cities or None,
        restaurant_ids=restaurant_ids or None,
        campaign_ids=campaign_ids or None,
    )


@st.cache_data(ttl=1800)
def cached_city_perf(
    start_date: str,
    end_date: str,
    cities: Tuple[str, ...],
    restaurant_ids: Tuple[str, ...],
    campaign_ids: Tuple[str, ...],
) -> pd.DataFrame:
    return get_city_performance(
        start_date=start_date,
        end_date=end_date,
        cities=cities or None,
        restaurant_ids=restaurant_ids or None,
        campaign_ids=campaign_ids or None,
    )


@st.cache_data(ttl=1800)
def cached_campaign_perf(
    start_date: str,
    end_date: str,
    cities: Tuple[str, ...],
    restaurant_ids: Tuple[str, ...],
    campaign_ids: Tuple[str, ...],
) -> pd.DataFrame:
    return get_campaign_performance(
        start_date=start_date,
        end_date=end_date,
        cities=cities or None,
        restaurant_ids=restaurant_ids or None,
        campaign_ids=campaign_ids or None,
    )


def main() -> None:
    bootstrap_warehouse()
    opts = load_filter_options()
    inc_data = load_causal_summary()
    w21_data = load_week21_summary()

    iroas_factor = float(inc_data["full_dose_response_w1_26"]["iroas"])
    inc_orders_per_inr = float(inc_data["full_dose_response_w1_26"]["orders_per_inr_spend"])

    # Header Banner
    st.markdown(
        """
        <div class="hero-banner">
            <h1>TOMATO ADS INTELLIGENCE</h1>
            <p>Is Boost Advertising Actually Incremental?  &bull;  Causal DiD, Attribution Audit &amp; Growth Analytics</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Sidebar Navigation & Filters
    with st.sidebar:
        st.markdown("### Navigation")
        page = st.radio(
            "Select Page",
            [
                "Executive Overview",
                "Ads Performance",
                "Incrementality Analysis",
                "Week 21 Root Cause",
                "Restaurant Dashboard",
                "AI Analyst",
            ],
            label_visibility="collapsed",
        )

        st.markdown("---")
        st.markdown("### Global Filters")
        date_range = st.date_input(
            "Date Range",
            value=(opts["min_date"], opts["max_date"]),
            min_value=opts["min_date"],
            max_value=opts["max_date"],
        )
        if isinstance(date_range, (list, tuple)) and len(date_range) == 2:
            start_dt, end_dt = date_range[0], date_range[1]
        else:
            start_dt, end_dt = opts["min_date"], opts["max_date"]

        sel_cities = st.multiselect("Cities", options=opts["cities"], default=[])

        rest_df = opts["restaurants"]
        if sel_cities:
            rest_df = rest_df[rest_df["city"].isin(sel_cities)]
        rest_options = [f"{r['restaurant_id']} — {r['name']}" for _, r in rest_df.iterrows()]
        sel_rest_labels = st.multiselect("Restaurants", options=rest_options, default=[])
        sel_rest_ids = tuple(lbl.split(" — ")[0] for lbl in sel_rest_labels)

        camp_df = opts["campaigns"]
        if sel_cities:
            camp_df = camp_df[camp_df["city"].isin(sel_cities)]
        if sel_rest_ids:
            camp_df = camp_df[camp_df["restaurant_id"].isin(sel_rest_ids)]
        camp_options = camp_df["campaign_id"].tolist()
        sel_camp_ids = tuple(st.multiselect("Campaigns", options=camp_options, default=[]))

        st.markdown("---")
        st.markdown("### Executive Deliverables")
        memo_path = REPORTS_DIR / "tomato_ads_cfo_memo.pdf"
        full_rep_path = REPORTS_DIR / "tomato_ads_full_report.pdf"
        if not memo_path.exists():
            generate_cfo_memo_pdf(memo_path)
        if not full_rep_path.exists():
            generate_full_report_pdf(memo_path, full_rep_path)
        st.download_button(
            "Download Full Assessment Report (PDF)",
            data=full_rep_path.read_bytes(),
            file_name="tomato_ads_full_report.pdf",
            mime="application/pdf",
            use_container_width=True,
        )
        st.download_button(
            "Download 1-Page CFO Memo (PDF)",
            data=memo_path.read_bytes(),
            file_name="tomato_ads_cfo_memo.pdf",
            mime="application/pdf",
            use_container_width=True,
        )
        bq_df = load_business_questions()
        st.download_button(
            "Download 15 Business Questions (CSV)",
            data=bq_df.to_csv(index=False).encode("utf-8"),
            file_name="business_questions.csv",
            mime="text/csv",
            use_container_width=True,
        )

    f_start = str(start_dt)
    f_end = str(end_dt)
    f_cities = tuple(sel_cities)

    # =========================================================================
    # PAGE 1: EXECUTIVE OVERVIEW
    # =========================================================================
    if page == "Executive Overview":
        st.subheader("Executive Overview")
        kpis = cached_exec_kpis(f_start, f_end, f_cities, sel_rest_ids, sel_camp_ids, iroas_factor, inc_orders_per_inr)
        weekly = cached_weekly(f_start, f_end, f_cities, sel_rest_ids, sel_camp_ids)
        city_perf = cached_city_perf(f_start, f_end, f_cities, sel_rest_ids, sel_camp_ids)
        camp_perf = cached_campaign_perf(f_start, f_end, f_cities, sel_rest_ids, sel_camp_ids)

        st.markdown(
            f"""
            <div class="verdict-box">
            <b>Headline Conclusion:</b> While Sales reports <b>{kpis['attributed_roas']:.2f}x Attributed ROAS</b>
            (based on 24h last-click attribution), staggered Difference-in-Differences shows Boost's causal
            <b>Incremental ROAS is only {kpis['incremental_roas']:.2f}x</b> (95% CI: 0.42x–0.97x).
            Roughly <b>75.7%</b> of attributed orders would have occurred organically without Boost.
            </div>
            """,
            unsafe_allow_html=True,
        )

        # 10 KPI Cards in 2 rows of 5
        r1 = st.columns(5)
        r1[0].markdown(kpi_card("Total GMV (Delivered)", fmt_inr(kpis["delivered_gmv_inr"]), f"₹{kpis['delivered_gmv_inr']:,.0f}"), unsafe_allow_html=True)
        r1[1].markdown(kpi_card("Advertising Spend", fmt_inr(kpis["ad_spend_inr"]), f"CPC ₹{kpis['cpc_inr']:.2f}"), unsafe_allow_html=True)
        r1[2].markdown(kpi_card("Impressions", f"{kpis['impressions']/1e6:.2f}M", f"Viewable: {kpis['viewable_impressions']/1e6:.2f}M"), unsafe_allow_html=True)
        r1[3].markdown(kpi_card("Clicks", f"{kpis['clicks']:,}", f"CTR {kpis['ctr']*100:.2f}%"), unsafe_allow_html=True)
        r1[4].markdown(kpi_card("Delivered Orders", f"{kpis['delivered_orders']:,}", f"24h Attr: {kpis['attributed_orders_24h']:,}"), unsafe_allow_html=True)

        r2 = st.columns(5)
        r2[0].markdown(kpi_card("Attributed ROAS", f"{kpis['attributed_roas']:.2f}x", "Sales naive benchmark (~3x)", tone="warn"), unsafe_allow_html=True)
        r2[1].markdown(kpi_card("Incremental ROAS", f"{kpis['incremental_roas']:.2f}x", "Causal DiD (95% CI: 0.42–0.97x)"), unsafe_allow_html=True)
        r2[2].markdown(kpi_card("CTR", f"{kpis['ctr']*100:.2f}%", f"Viewable CTR {kpis['viewable_ctr']*100:.2f}%", tone="teal"), unsafe_allow_html=True)
        r2[3].markdown(kpi_card("Conversion Rate", f"{kpis['conversion_rate']*100:.2f}%", "24h delivered orders / clicks", tone="teal"), unsafe_allow_html=True)
        r2[4].markdown(kpi_card("Average Order Value", f"₹{kpis['aov_inr']:,.2f}", f"CPO ₹{kpis['cpo_inr']:,.2f}"), unsafe_allow_html=True)

        # Charts Row 1: Weekly GMV Trend & Ad Spend vs GMV
        c1, c2 = st.columns(2)
        with c1:
            fig_gmv = go.Figure()
            fig_gmv.add_trace(
                go.Scatter(
                    x=weekly["rel_week"],
                    y=weekly["delivered_gmv_inr"],
                    mode="lines+markers",
                    name="Delivered GMV (INR)",
                    line=dict(color=TOMATO_RED, width=3),
                    fill="tozeroy",
                    fillcolor="rgba(226,55,68,0.08)",
                )
            )
            fig_gmv.add_vline(x=9, line_dash="dash", line_color=BLUE_ACCENT, annotation_text="Early Launch (W9)")
            fig_gmv.add_vline(x=17, line_dash="dash", line_color=TEAL_ACCENT, annotation_text="Late Launch (W17)")
            fig_gmv.add_vline(x=21, line_dash="dot", line_color=AMBER_ACCENT, annotation_text="W21 Anomaly")
            fig_gmv.update_layout(title="1. Weekly Delivered GMV Trend", xaxis_title="Week (1–26)", yaxis_title="GMV (INR)", height=360, margin=dict(l=20, r=20, t=45, b=30))
            st.plotly_chart(fig_gmv, use_container_width=True)

        with c2:
            fig_sv = go.Figure()
            fig_sv.add_trace(go.Bar(x=weekly["rel_week"], y=weekly["ad_spend_inr"], name="Ad Spend (INR)", marker_color="#FCA5A5", yaxis="y"))
            fig_sv.add_trace(go.Scatter(x=weekly["rel_week"], y=weekly["attributed_gmv_inr"], name="Attributed GMV (INR)", line=dict(color=TOMATO_RED, width=3), yaxis="y2"))
            fig_sv.update_layout(
                title="2. Advertising Spend vs Attributed GMV",
                xaxis_title="Week (1–26)",
                yaxis=dict(title="Ad Spend (INR)"),
                yaxis2=dict(title="Attributed GMV (INR)", overlaying="y", side="right"),
                legend=dict(orientation="h", y=1.12),
                height=360,
                margin=dict(l=20, r=20, t=55, b=30),
            )
            st.plotly_chart(fig_sv, use_container_width=True)

        # Charts Row 2: ROAS by City & Orders by City
        c3, c4 = st.columns(2)
        with c3:
            het_city = {r["segment"]: r["iroas"] for r in inc_data["heterogeneity"]["by_city"]}
            cp_plot = city_perf.copy()
            cp_plot["causal_iroas"] = cp_plot["city"].map(het_city).fillna(iroas_factor)
            fig_roas = go.Figure()
            fig_roas.add_trace(go.Bar(y=cp_plot["city"], x=cp_plot["attributed_roas"], orientation="h", name="Attributed ROAS (Naive)", marker_color="#FCA5A5"))
            fig_roas.add_trace(go.Bar(y=cp_plot["city"], x=cp_plot["causal_iroas"], orientation="h", name="Causal Incremental ROAS", marker_color=TOMATO_RED))
            fig_roas.add_vline(x=1.0, line_dash="dash", line_color=TEAL_ACCENT, annotation_text="Break-even (1.0x)")
            fig_roas.add_vline(x=3.0, line_dash="dot", line_color=SLATE_GRAY, annotation_text="Sales Claim (3.0x)")
            fig_roas.update_layout(title="3. ROAS by City: Attributed vs Causal Incremental", barmode="group", xaxis_title="ROAS (x)", height=370, margin=dict(l=20, r=20, t=45, b=30))
            st.plotly_chart(fig_roas, use_container_width=True)

        with c4:
            cp_ord = city_perf.sort_values("delivered_orders", ascending=True).copy()
            cp_ord["organic_orders"] = (cp_ord["delivered_orders"] - cp_ord["attributed_orders"]).clip(lower=0)
            fig_ord = go.Figure()
            fig_ord.add_trace(go.Bar(y=cp_ord["city"], x=cp_ord["organic_orders"], orientation="h", name="Organic Orders", marker_color="#CBD5E1"))
            fig_ord.add_trace(go.Bar(y=cp_ord["city"], x=cp_ord["attributed_orders"], orientation="h", name="24h Attributed Orders", marker_color=TOMATO_RED))
            fig_ord.update_layout(title="4. Delivered Orders by City (Organic vs Attributed)", barmode="stack", xaxis_title="Orders", height=370, margin=dict(l=20, r=20, t=45, b=30))
            st.plotly_chart(fig_ord, use_container_width=True)

        # Charts Row 3: Campaign Performance, Organic vs Attributed Over Time, Ad Performance Over Time
        c5, c6, c7 = st.columns(3)
        with c5:
            fig_camp = px.scatter(
                camp_perf,
                x="ad_spend_inr",
                y="attributed_roas",
                color="performance_tier",
                hover_data=["campaign_id", "restaurant_name", "city", "cuisine", "rating"],
                title="5. Campaign Spend vs Attributed ROAS",
                color_discrete_map={
                    "Top Performer": TEAL_ACCENT,
                    "Moderate": BLUE_ACCENT,
                    "Underperforming": AMBER_ACCENT,
                    "High-Spend Low-Return": TOMATO_RED,
                },
            )
            fig_camp.add_hline(y=3.0, line_dash="dot", line_color=SLATE_GRAY)
            fig_camp.update_layout(xaxis_title="Ad Spend (INR)", yaxis_title="Attributed ROAS (x)", height=350, margin=dict(l=15, r=15, t=45, b=30))
            st.plotly_chart(fig_camp, use_container_width=True)

        with c6:
            fig_oa = go.Figure()
            fig_oa.add_trace(go.Bar(x=weekly["rel_week"], y=weekly["organic_orders"], name="Organic", marker_color="#94A3B8"))
            fig_oa.add_trace(go.Bar(x=weekly["rel_week"], y=weekly["attributed_orders"], name="24h Attributed", marker_color=TOMATO_RED))
            fig_oa.update_layout(title="6. Organic vs Attributed Orders Over Time", barmode="stack", xaxis_title="Week", yaxis_title="Orders", height=350, margin=dict(l=15, r=15, t=45, b=30))
            st.plotly_chart(fig_oa, use_container_width=True)

        with c7:
            ad_wk = weekly[weekly["clicks"] > 0]
            fig_ad = go.Figure()
            fig_ad.add_trace(go.Scatter(x=ad_wk["rel_week"], y=ad_wk["ctr"] * 100, mode="lines+markers", name="CTR (%)", line=dict(color=BLUE_ACCENT, width=2.5)))
            fig_ad.add_trace(go.Scatter(x=ad_wk["rel_week"], y=ad_wk["cvr"] * 100, mode="lines+markers", name="CVR (%)", line=dict(color=TOMATO_RED, width=2.5)))
            fig_ad.update_layout(title="7. Advertising CTR & CVR Over Time", xaxis_title="Week", yaxis_title="Rate (%)", height=350, margin=dict(l=15, r=15, t=45, b=30))
            st.plotly_chart(fig_ad, use_container_width=True)

    # =========================================================================
    # PAGE 2: ADS PERFORMANCE
    # =========================================================================
    elif page == "Ads Performance":
        st.subheader("Ads Funnel, Campaign Efficiency & Budget Reallocation")
        st.markdown(
            """
            <div class="info-box">
            <b>Metric Distinction:</b> Tables below report <b>Attributed ROAS</b> (24h last-click delivered GMV / spend = <b>3.12x</b> overall).
            For investment decisions, discount attributed ROAS by the causal incrementality factor (~22%–24% true incrementality,
            or <b>0.70x causal iROAS</b> overall). Low-rated restaurants (&lt;=3.7) deliver ~0.03x causal iROAS despite generating clicks.
            </div>
            """,
            unsafe_allow_html=True,
        )

        camp_perf = cached_campaign_perf(f_start, f_end, f_cities, sel_rest_ids, sel_camp_ids)
        city_perf = cached_city_perf(f_start, f_end, f_cities, sel_rest_ids, sel_camp_ids)
        attr_sens = get_attribution_sensitivity()

        # Attribution window sensitivity + City funnel
        col_a, col_b = st.columns(2)
        with col_a:
            fig_sens = px.bar(
                attr_sens,
                x="window",
                y="attributed_roas",
                text=attr_sens["attributed_roas"].map(lambda x: f"{x:.2f}x"),
                title="Attribution Window Sensitivity (Explaining Sales' ~3x ROAS)",
                color_discrete_sequence=[TOMATO_RED],
            )
            fig_sens.add_hline(y=3.0, line_dash="dash", line_color=TOMATO_DARK, annotation_text="Sales Claim (3.0x)")
            fig_sens.add_hline(y=iroas_factor, line_dash="dot", line_color=TEAL_ACCENT, annotation_text=f"Causal iROAS ({iroas_factor:.2f}x)")
            fig_sens.update_layout(xaxis_title="Last-Click Window", yaxis_title="Attributed ROAS (x)", height=360)
            st.plotly_chart(fig_sens, use_container_width=True)

        with col_b:
            fig_city_fun = px.scatter(
                city_perf,
                x="ctr",
                y="cvr",
                size="ad_spend_inr",
                color="attributed_roas",
                text="city",
                title="City Ads Efficiency: CTR vs Conversion Rate (Size = Spend)",
                color_continuous_scale="Reds",
            )
            fig_city_fun.update_traces(textposition="top center")
            fig_city_fun.update_layout(xaxis_tickformat=".1%", yaxis_tickformat=".1%", height=360)
            st.plotly_chart(fig_city_fun, use_container_width=True)

        # Campaign segments: Best vs High-Spend Low-Return + Budget Reallocation
        st.markdown("#### Campaign Portfolio Segments & Budget Utilization")
        t1, t2, t3, t4 = st.columns(4)
        top_df = camp_perf[camp_perf["performance_tier"] == "Top Performer"]
        waste_df = camp_perf[camp_perf["performance_tier"] == "High-Spend Low-Return"]
        t1.markdown(kpi_card("Active Campaigns", f"{len(camp_perf):,}", f"Mean Budget Util: {camp_perf['budget_utilization'].mean()*100:.1f}%"), unsafe_allow_html=True)
        t2.markdown(kpi_card("Top Performers (>=3.5x)", f"{len(top_df):,}", f"Spend {fmt_inr(top_df['ad_spend_inr'].sum())}", tone="teal"), unsafe_allow_html=True)
        t3.markdown(kpi_card("High-Spend Low-Return", f"{len(waste_df):,}", f"Spend at Risk {fmt_inr(waste_df['ad_spend_inr'].sum())}", tone="warn"), unsafe_allow_html=True)
        low_rat_spend = camp_perf[camp_perf["rating"] <= 3.7]["ad_spend_inr"].sum()
        t4.markdown(kpi_card("Spend on <=3.7 Rated", fmt_inr(low_rat_spend), "Zero causal iROAS (~0.03x)"), unsafe_allow_html=True)

        tab1, tab2, tab3, tab4 = st.tabs(["Top Campaigns", "High-Spend Low-Return (Waste Risk)", "City & Cuisine Table", "Budget Reallocation Simulator"])
        with tab1:
            cols = ["campaign_id", "restaurant_name", "city", "cuisine", "rating", "objective", "impressions", "clicks", "attributed_orders_24h", "ctr", "cvr", "cpc_inr", "cpo_inr", "ad_spend_inr", "attributed_roas", "budget_utilization"]
            st.dataframe(camp_perf.sort_values("attributed_roas", ascending=False)[cols].head(25), use_container_width=True)
        with tab2:
            st.dataframe(waste_df.sort_values("ad_spend_inr", ascending=False)[cols].head(25), use_container_width=True)
        with tab3:
            st.dataframe(city_perf, use_container_width=True)
        with tab4:
            st.markdown("**Simple Spend Reallocation Optimizer:** Shift wasted budget from low-rating (<=3.7, iROAS 0.03x) and low-yield campaigns to high-rating (>=4.2) & top-iROAS cities (Delhi 1.25x, Jaipur 0.86x, Ahmedabad 0.83x).")
            shift_pct = st.slider("Percentage of <=3.7-rated spend to reallocate to >=4.2-rated Delhi/Pizza/Healthy campaigns", 0, 100, 75, 5)
            reallocated = low_rat_spend * (shift_pct / 100.0)
            current_gmv = reallocated * 0.0315
            new_gmv = reallocated * 0.95
            st.success(f"Reallocating {fmt_inr(reallocated)} raises expected incremental GMV from {fmt_inr(current_gmv)} to ~{fmt_inr(new_gmv)} (+{fmt_inr(new_gmv - current_gmv)} net gain without increasing total ad spend).")

    # =========================================================================
    # PAGE 3: INCREMENTALITY ANALYSIS
    # =========================================================================
    elif page == "Incrementality Analysis":
        st.subheader("Causal Incrementality Analysis — Staggered Difference-in-Differences")
        dr = inc_data["full_dose_response_w1_26"]
        c16 = inc_data["clean_did_w1_16"]
        pt = inc_data["parallel_trends_diagnostics"]
        naive = inc_data["naive_attribution"]

        st.markdown(
            f"""
            <div class="verdict-box">
            <b>Causal Verdict:</b> Boost generates statistically significant incremental demand
            (<b>+{dr['incremental_orders_6m']:,.0f} orders</b>, <b>+{fmt_inr(dr['incremental_gmv_6m_inr'])} GMV</b>, p &lt; 0.001),
            but <b>Incremental ROAS is only {dr['iroas']:.2f}x</b> (95% CI: {dr['iroas_ci_95_hc1'][0]:.2f}x–{dr['iroas_ci_95_hc1'][1]:.2f}x;
            {c16['iroas_w9_16']:.2f}x in clean W1–W16 2x2 DiD). Sales' claimed <b>3.0x ROAS is NOT supported</b> —
            naive attribution overstates causal return by <b>{dr['overstatement_ratio_naive_vs_inc']:.2f}x</b>.
            </div>
            """,
            unsafe_allow_html=True,
        )

        k1, k2, k3, k4, k5 = st.columns(5)
        k1.markdown(kpi_card("Naive ROAS (Sales)", f"{naive['naive_roas']:.2f}x", "24h attributed GMV / spend", tone="warn"), unsafe_allow_html=True)
        k2.markdown(kpi_card("Clean W1–16 iROAS", f"{c16['iroas_w9_16']:.2f}x", f"95% CI [{c16['iroas_w9_16_ci_95'][0]:.2f}x, {c16['iroas_w9_16_ci_95'][1]:.2f}x]"), unsafe_allow_html=True)
        k3.markdown(kpi_card("Full 26-Wk iROAS", f"{dr['iroas']:.2f}x", f"95% CI [{dr['iroas_ci_95_hc1'][0]:.2f}x, {dr['iroas_ci_95_hc1'][1]:.2f}x]"), unsafe_allow_html=True)
        k4.markdown(kpi_card("Incremental Orders", f"{dr['incremental_orders_6m']:,.0f}", f"24.3% of {naive['attributed_orders_24h']:,} attr orders", tone="teal"), unsafe_allow_html=True)
        k5.markdown(kpi_card("Pre-Trends Test (W1–8)", f"p = {pt['pre_trend_p_value_gmv']:.3f}", f"F = {pt['pre_trend_f_stat_gmv']:.2f} (Parallel trends hold)", tone="teal"), unsafe_allow_html=True)

        # Parallel trends + Event Study
        col1, col2 = st.columns(2)
        with col1:
            cw_df = pd.DataFrame(inc_data["cohort_weekly"])
            fig_pt = px.line(
                cw_df,
                x="rel_week",
                y="avg_gmv_per_city",
                color="launch_cohort",
                markers=True,
                title="Parallel Trends: Mean Weekly Delivered GMV per City (Early vs Late)",
                color_discrete_map={"Early (Jun 1)": TOMATO_RED, "Late (Jul 27)": BLUE_ACCENT},
            )
            fig_pt.add_vline(x=9, line_dash="dash", line_color=TOMATO_RED, annotation_text="Early Launch (W9)")
            fig_pt.add_vline(x=17, line_dash="dash", line_color=BLUE_ACCENT, annotation_text="Late Launch (W17)")
            fig_pt.update_layout(xaxis_title="Week (1–26)", yaxis_title="Avg Delivered GMV / City (INR)", height=370)
            st.plotly_chart(fig_pt, use_container_width=True)

        with col2:
            es_df = pd.DataFrame(pt["event_study"])
            fig_es = go.Figure()
            fig_es.add_trace(
                go.Scatter(
                    x=es_df["event_time"],
                    y=es_df["gmv_coef"],
                    error_y=dict(
                        type="data",
                        symmetric=False,
                        array=es_df["gmv_ci_high"] - es_df["gmv_coef"],
                        arrayminus=es_df["gmv_coef"] - es_df["gmv_ci_low"],
                    ),
                    mode="lines+markers",
                    line=dict(color=TOMATO_RED, width=2.5),
                    name="DiD Coefficient (vs W8)",
                )
            )
            fig_es.add_hline(y=0, line_dash="dash", line_color=SLATE_GRAY)
            fig_es.add_vline(x=-0.5, line_dash="dot", line_color=BLUE_ACCENT, annotation_text="Early Launch")
            fig_es.update_layout(title="Event Study (W1–W16, Early vs Late Cities, 95% CI)", xaxis_title="Weeks Relative to Launch (t=0 is W9)", yaxis_title="Incremental GMV / City-Week (INR)", height=370)
            st.plotly_chart(fig_es, use_container_width=True)

        # Estimator comparison + Selection bias explanation + Heterogeneity
        col3, col4 = st.columns(2)
        with col3:
            comp_df = pd.DataFrame(
                [
                    {"Method": "Sales Claim", "ROAS": 3.0, "Low": 3.0, "High": 3.0},
                    {"Method": "Naive 24h Attributed", "ROAS": naive["naive_roas"], "Low": naive["naive_roas"], "High": naive["naive_roas"]},
                    {"Method": "Causal W1-16 2x2 DiD", "ROAS": c16["iroas_w9_16"], "Low": c16["iroas_w9_16_ci_95"][0], "High": c16["iroas_w9_16_ci_95"][1]},
                    {"Method": "Causal W1-26 Dose-Resp", "ROAS": dr["iroas"], "Low": dr["iroas_ci_95_hc1"][0], "High": dr["iroas_ci_95_hc1"][1]},
                    {"Method": "Adopter Panel DiD", "ROAS": inc_data["adopter_panel_w1_26"]["iroas"], "Low": inc_data["adopter_panel_w1_26"]["ci_95_cluster"][0], "High": inc_data["adopter_panel_w1_26"]["ci_95_cluster"][1]},
                ]
            )
            fig_cmp = go.Figure()
            fig_cmp.add_trace(
                go.Bar(
                    x=comp_df["Method"],
                    y=comp_df["ROAS"],
                    error_y=dict(type="data", symmetric=False, array=comp_df["High"] - comp_df["ROAS"], arrayminus=comp_df["ROAS"] - comp_df["Low"]),
                    marker_color=["#9CA3AF", "#FCA5A5", TOMATO_RED, TOMATO_RED, "#B91C1C"],
                    text=comp_df["ROAS"].map(lambda x: f"{x:.2f}x"),
                    textposition="outside",
                )
            )
            fig_cmp.add_hline(y=1.0, line_dash="dash", line_color=TEAL_ACCENT, annotation_text="Break-even (1.0x)")
            fig_cmp.update_layout(title="Naive vs Causal Incremental ROAS Comparison", yaxis_title="ROAS (x)", height=370)
            st.plotly_chart(fig_cmp, use_container_width=True)

        with col4:
            seg_choice = st.selectbox("Heterogeneous iROAS Breakdown", ["By Rating Band", "By City", "By Cuisine", "By Campaign Objective"])
            seg_map = {
                "By Rating Band": inc_data["heterogeneity"]["by_rating_band"],
                "By City": inc_data["heterogeneity"]["by_city"],
                "By Cuisine": inc_data["heterogeneity"]["by_cuisine"],
                "By Campaign Objective": inc_data["heterogeneity"]["by_objective"],
            }
            hdf = pd.DataFrame(seg_map[seg_choice])
            fig_het = go.Figure()
            fig_het.add_trace(
                go.Bar(
                    x=hdf["segment"],
                    y=hdf["iroas"],
                    error_y=dict(type="data", symmetric=False, array=hdf["ci_high"] - hdf["iroas"], arrayminus=hdf["iroas"] - hdf["ci_low"]),
                    marker_color=[TEAL_ACCENT if x >= 1.0 else (TOMATO_RED if x < 0.2 else BLUE_ACCENT) for x in hdf["iroas"]],
                    text=hdf["iroas"].map(lambda x: f"{x:.2f}x"),
                    textposition="outside",
                )
            )
            fig_het.add_hline(y=1.0, line_dash="dash", line_color=TEAL_ACCENT)
            fig_het.update_layout(title=f"Causal Incremental ROAS {seg_choice} (95% CI)", yaxis_title="iROAS (x)", height=330)
            st.plotly_chart(fig_het, use_container_width=True)

        st.markdown("#### Why Naive Adopter Comparisons Fail & Key Limitations")
        st.write(
            f"- **Selection Bias Proven (Placebo Test):** Future Boost adopters in Late cities already grew **+₹{pt['selection_bias_placebo_gmv_per_rest_wk']:,.0f}/restaurant-week** "
            f"(p = {pt['selection_bias_placebo_p_value']:.2e}) relative to non-adopters during Weeks 9–16 *before Boost launched in their cities*.\n"
            f"- **No Negative Cannibalization:** Non-adopters in Early vs Late cities during Weeks 1–16 show no decline (+₹{pt['non_adopter_spillover_gmv_per_rest_wk']:.0f}/wk, p = {pt['non_adopter_spillover_p_value']:.2f}).\n"
            f"- **Staggered-Adoption Limitation:** After Week 16 all 9 cities are treated, so there are no never-treated control cities in W17–W26. "
            f"We therefore pair the uncontaminated W1–W16 2×2 city DiD (`0.56x`) with a W1–W26 city-week dose-response DiD (`0.70x`) and adopter-only panel (`0.71x`), "
            f"explicitly controlling for rainfall, festivals, and the Week 21 Kolkata outage. Clustered SEs across 9 city clusters yield a wider 95% CI of [0.29x, 1.11x]."
        )

    # =========================================================================
    # PAGE 4: WEEK 21 ROOT CAUSE
    # =========================================================================
    elif page == "Week 21 Root Cause":
        st.subheader("Week 21 GMV Anomaly — Forensic Root-Cause Investigation")
        ai = w21_data["all_india_w20_vs_w21"]
        ka = w21_data["kolkata_anomaly"]
        rc = w21_data["planted_root_cause"]
        lmdi = w21_data["lmdi_decomposition_kolkata"]

        st.markdown(
            f"""
            <div class="verdict-box">
            <b>Planted Root Cause Found:</b> In Week 21 (24–30 Aug 2026), <b>Kolkata delivered GMV crashed -20.91% (-₹{ka['absolute_gmv_decline_inr']:,.0f})</b>
            from ₹{ka['w20_delivered_gmv_inr']:,.0f} to ₹{ka['w21_delivered_gmv_inr']:,.0f}. All-India GMV appeared positive (+0.67%, +₹{ai['delivered_gmv_change_inr']:,.0f})
            only because <b>Raksha Bandhan (28 Aug)</b> boosted 5 cities and masked Kolkata.
            Transaction logs prove an isolated <b>Android v7.4.0 UPI payment failure bug (64.47% UPI failure rate; 606/940 UPI orders failed;
            ₹{rc['v740_failed_gmv_inr']:,.0f} lost GMV)</b> deployed only in Kolkata Aug 24–29, fixed by <b>v7.4.1</b> on Aug 30.
            </div>
            """,
            unsafe_allow_html=True,
        )

        k1, k2, k3, k4, k5 = st.columns(5)
        k1.markdown(kpi_card("Kolkata W20 GMV", fmt_inr(ka["w20_delivered_gmv_inr"]), f"{ka['w20_delivered_orders']:,} delivered orders"), unsafe_allow_html=True)
        k2.markdown(kpi_card("Kolkata W21 GMV", fmt_inr(ka["w21_delivered_gmv_inr"]), f"-{abs(ka['pct_gmv_decline'])*100:.2f}% (-₹{ka['absolute_gmv_decline_inr']:,.0f})"), unsafe_allow_html=True)
        k3.markdown(kpi_card("W21 Completion Rate", f"{ka['w21_completion_rate']*100:.2f}%", f"Down from {ka['w20_completion_rate']*100:.2f}% in W20", tone="warn"), unsafe_allow_html=True)
        k4.markdown(kpi_card("Android v7.4.0 UPI Fail", f"{rc['v740_upi_fail_pct']:.2f}%", f"{rc['v740_upi_failed']}/{rc['v740_upi_attempts']} UPI attempts failed"), unsafe_allow_html=True)
        k5.markdown(kpi_card("All-India W21 Change", f"+{ai['delivered_gmv_change_pct']*100:.2f}%", f"+₹{ai['delivered_gmv_change_inr']:,.0f} (Raksha Bandhan mask)", tone="teal"), unsafe_allow_html=True)

        c1, c2 = st.columns(2)
        with c1:
            kw = pd.DataFrame(w21_data["kolkata_weekly"])
            fig_kw = go.Figure()
            fig_kw.add_trace(go.Scatter(x=kw["rel_week"], y=kw["delivered_gmv_inr"], mode="lines+markers", name="Kolkata Delivered GMV", line=dict(color=TOMATO_RED, width=3)))
            w21_row = kw[kw["rel_week"] == 21].iloc[0]
            fig_kw.add_trace(go.Scatter(x=[21], y=[w21_row["delivered_gmv_inr"]], mode="markers+text", text=["W21 Outage (₹14.99L)"], textposition="bottom center", marker=dict(color="#1C1C1C", size=12), showlegend=False))
            fig_kw.update_layout(title="1. Kolkata 26-Week Delivered GMV Trend (W21 Anomaly)", xaxis_title="Week", yaxis_title="Delivered GMV (INR)", height=360)
            st.plotly_chart(fig_kw, use_container_width=True)

        with c2:
            cb = pd.DataFrame(w21_data["city_bridge"])
            fig_cb = px.bar(
                cb,
                x="city",
                y="gmv_diff_inr",
                color="w21_has_festival",
                title="2. City-Wise GMV Change (Week 20 to Week 21)",
                labels={"w21_has_festival": "Raksha Bandhan (1=Yes)", "gmv_diff_inr": "GMV Change (INR)"},
                color_discrete_map={0: TOMATO_RED, 1: TEAL_ACCENT},
                text=cb["gmv_pct_change"].map(lambda x: f"{x*100:+.1f}%"),
            )
            fig_cb.update_traces(textposition="outside")
            fig_cb.update_layout(height=360)
            st.plotly_chart(fig_cb, use_container_width=True)

        c3, c4 = st.columns(2)
        with c3:
            # LMDI Decomposition Waterfall
            wf = go.Figure(
                go.Waterfall(
                    measure=["relative", "relative", "relative", "relative", "total"],
                    x=["Traffic (Sessions)", "Attempt Rate", "Completion Rate (v7.4.0)", "AOV", "Net Kolkata W21 Drop"],
                    y=[
                        lmdi["traffic_sessions_effect_inr"],
                        lmdi["attempt_rate_effect_inr"],
                        lmdi["completion_rate_effect_inr"],
                        lmdi["aov_effect_inr"],
                        lmdi["total_gmv_change_inr"],
                    ],
                    text=[
                        f"{lmdi['traffic_sessions_effect_inr']:+,.0f}",
                        f"{lmdi['attempt_rate_effect_inr']:+,.0f}",
                        f"{lmdi['completion_rate_effect_inr']:+,.0f}",
                        f"{lmdi['aov_effect_inr']:+,.0f}",
                        f"{lmdi['total_gmv_change_inr']:+,.0f}",
                    ],
                    decreasing=dict(marker=dict(color=TOMATO_RED)),
                    increasing=dict(marker=dict(color=TEAL_ACCENT)),
                    totals=dict(marker=dict(color=TOMATO_DARK)),
                )
            )
            wf.update_layout(title="3. LMDI Decomposition of Kolkata GMV Drop (86% Completion Collapse)", yaxis_title="GMV Impact (INR)", height=370)
            st.plotly_chart(wf, use_container_width=True)

        with c4:
            kd = pd.DataFrame(w21_data["kolkata_daily"])
            fig_kd = go.Figure()
            fig_kd.add_trace(go.Bar(x=kd["order_date"], y=kd["payment_failed_orders"], name="Payment Failed Orders", marker_color=TOMATO_RED, yaxis="y"))
            fig_kd.add_trace(go.Scatter(x=kd["order_date"], y=kd["delivered_gmv"], name="Delivered GMV (INR)", line=dict(color=TOMATO_DARK, width=2.5), yaxis="y2"))
            fig_kd.update_layout(
                title="4. Kolkata Daily Payment Failures vs Delivered GMV (W20–W22)",
                yaxis=dict(title="Payment Failed Orders"),
                yaxis2=dict(title="Delivered GMV (INR)", overlaying="y", side="right"),
                legend=dict(orientation="h", y=1.12),
                height=370,
            )
            st.plotly_chart(fig_kd, use_container_width=True)

        st.markdown("#### Version x Payment Method Causal Isolation (Kolkata Week 21)")
        vpm = pd.DataFrame(w21_data["kolkata_version_payment_matrix"])
        fig_pm = px.bar(
            vpm[vpm["platform"] == "android"],
            x="payment_method",
            y="payment_fail_pct",
            color="app_version",
            barmode="group",
            title="5. Android Payment Failure Rate by App Version & Payment Method (Kolkata W21)",
            text=vpm[vpm["platform"] == "android"]["payment_fail_pct"].map(lambda x: f"{x:.1f}%"),
            color_discrete_map={"7.3.5": "#94A3B8", "7.4.0": TOMATO_RED, "7.4.1": TEAL_ACCENT},
        )
        fig_pm.update_layout(yaxis_title="Payment Failure Rate (%)", height=340)
        st.plotly_chart(fig_pm, use_container_width=True)

        st.info(
            "**Correlation vs Causal Proof:** Rainfall in Kolkata during Week 21 (240.7 mm total) was moderately elevated, which could tempt a false weather attribution. "
            "However, traffic (sessions -1.43%) and order attempts (-1.08%) barely changed, and iOS/Web/Android-7.3.5 orders in Kolkata showed normal ~1–2% failure rates. "
            "Failures occurred exclusively on Android **7.4.0** + **UPI** (64.47% failure rate) and vanished immediately upon the **7.4.1** hotfix on Aug 30."
        )

    # =========================================================================
    # PAGE 5: RESTAURANT DASHBOARD (PRIVACY-SCOPED SINGLE MERCHANT VIEW)
    # =========================================================================
    elif page == "Restaurant Dashboard":
        st.subheader("Merchant Partner Dashboard — Boost Performance & Advisory")
        st.caption("Confidential partner view: displays data strictly for the selected restaurant only.")

        rest_df = opts["restaurants"]
        # Put active Boost advertisers first for easy exploration
        rest_df = rest_df.sort_values(["ever_ran_boost", "restaurant_id"], ascending=[False, True])
        rest_labels = [
            f"{r['restaurant_id']} — {r['name']} ({r['city']}, {r['cuisine']}, ★{r['rating']}{' • Boost' if r['ever_ran_boost'] else ''})"
            for _, r in rest_df.iterrows()
        ]
        selected_lbl = st.selectbox("Select Restaurant Partner", rest_labels, index=0)
        rid = selected_lbl.split(" — ")[0]

        con = get_connection(read_only=True)
        try:
            r_meta = con.execute("SELECT * FROM dim_restaurant WHERE restaurant_id = ?", [rid]).df().iloc[0]
            r_wk = con.execute(
                "SELECT * FROM mart_restaurant_weekly WHERE restaurant_id = ? ORDER BY rel_week", [rid]
            ).df()
            r_camp = con.execute("SELECT * FROM dim_campaign WHERE restaurant_id = ?", [rid]).df()
        finally:
            con.close()

        rkpis = get_executive_kpis(
            restaurant_ids=[rid],
            iroas_factor=iroas_factor,
            inc_orders_per_inr=inc_orders_per_inr,
        )
        # Estimate budget utilization if campaign ran
        budget_util = 0.0
        camp_info = None
        if len(r_camp) > 0:
            camp_info = r_camp.iloc[0]
            c_perf = get_campaign_performance(restaurant_ids=[rid])
            if len(c_perf) > 0:
                budget_util = float(c_perf.iloc[0]["budget_utilization"])

        st.markdown(
            f"**{r_meta['name']}** (`{rid}`) &bull; City: **{r_meta['city']}** &bull; Cuisine: **{r_meta['cuisine']}** &bull; "
            f"Rating: **★{r_meta['rating']}** ({r_meta['rating_band']}) &bull; Launch Cohort: **{r_meta['launch_cohort']}**"
        )

        m1, m2, m3, m4, m5, m6, m7 = st.columns(7)
        m1.markdown(kpi_card("Restaurant GMV", fmt_inr(rkpis["delivered_gmv_inr"]), f"{rkpis['delivered_orders']:,} orders"), unsafe_allow_html=True)
        m2.markdown(kpi_card("Ad Spend", fmt_inr(rkpis["ad_spend_inr"]), f"{rkpis['clicks']:,} clicks"), unsafe_allow_html=True)
        m3.markdown(kpi_card("Attributed Orders", f"{rkpis['attributed_orders_24h']:,}", "24h last-click"), unsafe_allow_html=True)
        m4.markdown(kpi_card("Attributed ROAS", f"{rkpis['attributed_roas']:.2f}x", "Sales-style ROAS"), unsafe_allow_html=True)
        m5.markdown(kpi_card("CTR", f"{rkpis['ctr']*100:.2f}%", f"{rkpis['impressions']:,} impr", tone="teal"), unsafe_allow_html=True)
        m6.markdown(kpi_card("Conversion Rate", f"{rkpis['conversion_rate']*100:.2f}%", f"AOV ₹{rkpis['aov_inr']:,.0f}", tone="teal"), unsafe_allow_html=True)
        m7.markdown(kpi_card("Budget Utilization", f"{budget_util*100:.1f}%", f"Objective: {camp_info['objective'] if camp_info is not None else 'None'}"), unsafe_allow_html=True)

        c1, c2 = st.columns(2)
        with c1:
            fig_rw = go.Figure()
            fig_rw.add_trace(go.Scatter(x=r_wk["rel_week"], y=r_wk["delivered_gmv_inr"], mode="lines+markers", name="Total Delivered GMV", line=dict(color=TOMATO_RED, width=2.5)))
            fig_rw.add_trace(go.Bar(x=r_wk["rel_week"], y=r_wk["attributed_gmv_24h_inr"], name="24h Attributed GMV", marker_color="#FCA5A5"))
            launch_wk = 9 if bool(r_meta["launch_cohort"].startswith("Early")) else 17
            fig_rw.add_vline(x=launch_wk, line_dash="dash", line_color=BLUE_ACCENT, annotation_text=f"City Launch (W{launch_wk})")
            fig_rw.update_layout(title="Weekly GMV Trend & Ad-Attributed Share", xaxis_title="Week", yaxis_title="INR", height=350)
            st.plotly_chart(fig_rw, use_container_width=True)

        with c2:
            if camp_info is not None:
                active_wk = r_wk[r_wk["ad_spend_inr"] > 0].copy()
                active_wk["roas_wk"] = active_wk.apply(lambda r: r["attributed_gmv_24h_inr"] / r["ad_spend_inr"] if r["ad_spend_inr"] > 0 else 0, axis=1)
                fig_rc = go.Figure()
                fig_rc.add_trace(go.Bar(x=active_wk["rel_week"], y=active_wk["ad_spend_inr"], name="Weekly Spend (INR)", marker_color="#CBD5E1"))
                fig_rc.add_trace(go.Scatter(x=active_wk["rel_week"], y=active_wk["roas_wk"], name="Attributed ROAS (x)", yaxis="y2", line=dict(color=TOMATO_RED, width=2.5)))
                fig_rc.update_layout(
                    title=f"Campaign {camp_info['campaign_id']} Weekly Spend & ROAS",
                    yaxis=dict(title="Spend (INR)"),
                    yaxis2=dict(title="ROAS (x)", overlaying="y", side="right"),
                    height=350,
                )
                st.plotly_chart(fig_rc, use_container_width=True)
            else:
                st.info("This restaurant did not run any Boost campaigns during Apr–Oct 2026.")

        # Partner Recommendations
        st.markdown("#### Actionable Recommendations for This Restaurant")
        if camp_info is None:
            if float(r_meta["rating"]) >= 4.2:
                st.success("**Opportunity:** Your rating (★" + str(r_meta["rating"]) + ") is in the top tier where Boost shows ~0.81x causal iROAS (higher in Delhi/Pizza). Consider a capped test campaign only if CPC bids stay below ₹7.")
            else:
                st.warning("**Hold Off on Boost:** Focus first on lifting menu rating above 4.0 and organic conversion before investing in paid clicks.")
        else:
            rec_continue = float(r_meta["rating"]) >= 4.1 and rkpis["attributed_roas"] >= 3.0
            if rec_continue:
                st.success(f"**Continue (With Bid Discipline):** Campaign `{camp_info['campaign_id']}` achieves {rkpis['attributed_roas']:.2f}x attributed ROAS with ★{r_meta['rating']} rating. Keep CPC bid near ₹{min(float(camp_info['cpc_bid_inr']), 8.5):.2f} to protect true incremental margin.")
            elif float(r_meta["rating"]) <= 3.7:
                st.error(f"**Pause / Stop Wasted Spend:** Your rating (★{r_meta['rating']}) falls in the <=3.7 segment where causal iROAS averages just 0.03x. Paid clicks rarely convert incrementally until rating & menu quality improve.")
            else:
                st.warning(f"**Optimize Before Scaling:** Attributed ROAS is {rkpis['attributed_roas']:.2f}x (CVR {rkpis['conversion_rate']*100:.2f}%, budget utilization {budget_util*100:.1f}%). Lower CPC bid from ₹{camp_info['cpc_bid_inr']:.2f}, improve dish photos/combos to lift CVR, and target new-user acquisition.")

    # =========================================================================
    # PAGE 6: AI ANALYST & QUALITY / BUSINESS QUESTIONS EXPLORER
    # =========================================================================
    elif page == "AI Analyst":
        st.subheader("AI Business Analyst (Read-Only DuckDB Text-to-SQL)")
        gemini_active = bool(os.getenv("GEMINI_API_KEY", "").strip())
        st.markdown(
            f"""
            <div class="info-box">
            <b>Engine Mode:</b> {'Gemini Text-to-SQL + Semantic Fallback' if gemini_active else 'Deterministic Semantic SQL Template Engine (Free Tier / No API Key)'}
            &nbsp;|&nbsp; <b>Security:</b> AST-validated strictly read-only <code>SELECT</code> queries only (writes/DDL blocked).
            </div>
            """,
            unsafe_allow_html=True,
        )

        sample_qs = [
            "What is the overall ROAS?",
            "Which city generates the highest incremental ROAS?",
            "Did Boost generate incremental orders?",
            "What happened in week 21?",
            "Which campaigns waste the most budget?",
            "Compare campaign performance between cities.",
            "What is the difference between attributed and incremental ROAS?",
            "Which restaurants have the highest conversion rate?",
            "How much incremental GMV did Boost generate?",
            "Which campaigns should receive more budget?",
        ]
        st.markdown("**Try an example question:**")
        cols = st.columns(5)
        for idx, sq in enumerate(sample_qs):
            if cols[idx % 5].button(sq, key=f"sq_{idx}", use_container_width=True):
                st.session_state["ai_q"] = sq

        user_q = st.text_input(
            "Ask a natural-language business question about Tomato Ads:",
            value=st.session_state.get("ai_q", "What is the overall ROAS?"),
            key="ai_input",
        )
        if st.button("Ask AI Analyst", type="primary") or user_q:
            res = answer_question(user_q)
            status = res.get("status", "ok")
            if status == "refused":
                st.error(res["answer"])
            elif status == "needs_clarification":
                st.warning(res["answer"])
            else:
                st.success(res["answer"])

            c_val, c_mode = st.columns([1, 2])
            if res.get("value") is not None:
                c_val.metric("Headline Result Value", str(res["value"]))
            c_mode.caption(f"Execution mode: `{res.get('mode')}`" + (f" • Note: {res.get('limitations')}" if res.get("limitations") else ""))

            if res.get("sql"):
                with st.expander("Executed Read-Only DuckDB SQL", expanded=True):
                    st.code(res["sql"], language="sql")

            df_res = res.get("data")
            if isinstance(df_res, pd.DataFrame) and len(df_res) > 0:
                if res.get("chart_type") == "bar" and len(df_res) > 1 and len(df_res.columns) >= 2:
                    x_col = df_res.columns[0]
                    num_cols = df_res.select_dtypes(include="number").columns.tolist()
                    if num_cols:
                        y_col = num_cols[-1]
                        fig_ai = px.bar(df_res.head(15), x=x_col, y=y_col, color_discrete_sequence=[TOMATO_RED], title=f"{y_col} by {x_col}")
                        st.plotly_chart(fig_ai, use_container_width=True)
                st.dataframe(df_res, use_container_width=True)

        st.markdown("---")
        with st.expander("Verified 15 Business Questions & Data Quality Audit"):
            bq = load_business_questions()
            st.dataframe(bq[["question_id", "portal_required", "original_question", "actual_result", "business_interpretation"]], use_container_width=True)
            dq = load_quality_report()
            if dq:
                st.json(dq)


if __name__ == "__main__":
    main()
