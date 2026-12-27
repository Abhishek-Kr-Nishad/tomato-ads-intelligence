"""Consistent business metrics engine backed by DuckDB and semantic_layer/metrics.yml."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import pandas as pd
import yaml

from src.database import get_connection

PROJECT_ROOT = Path(__file__).resolve().parent.parent
METRICS_YML_PATH = PROJECT_ROOT / "semantic_layer" / "metrics.yml"


def load_semantic_layer() -> Dict[str, Any]:
    """Load metric definitions from semantic_layer/metrics.yml."""
    with open(METRICS_YML_PATH, "r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _build_order_where(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    cities: Optional[Sequence[str]] = None,
    restaurant_ids: Optional[Sequence[str]] = None,
    campaign_ids: Optional[Sequence[str]] = None,
) -> Tuple[str, list]:
    clauses = ["1=1"]
    params: list = []
    if start_date:
        clauses.append("o.order_date >= CAST(? AS DATE)")
        params.append(start_date)
    if end_date:
        clauses.append("o.order_date <= CAST(? AS DATE)")
        params.append(end_date)
    if cities:
        placeholders = ",".join(["?"] * len(cities))
        clauses.append(f"o.city IN ({placeholders})")
        params.extend(list(cities))
    if restaurant_ids:
        placeholders = ",".join(["?"] * len(restaurant_ids))
        clauses.append(f"o.restaurant_id IN ({placeholders})")
        params.extend(list(restaurant_ids))
    if campaign_ids:
        placeholders = ",".join(["?"] * len(campaign_ids))
        clauses.append(
            f"o.restaurant_id IN (SELECT DISTINCT restaurant_id FROM dim_campaign WHERE campaign_id IN ({placeholders}))"
        )
        params.extend(list(campaign_ids))
    return " AND ".join(clauses), params


def _build_ad_where(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    cities: Optional[Sequence[str]] = None,
    restaurant_ids: Optional[Sequence[str]] = None,
    campaign_ids: Optional[Sequence[str]] = None,
) -> Tuple[str, list]:
    clauses = ["1=1"]
    params: list = []
    if start_date:
        clauses.append("a.date_id >= CAST(? AS DATE)")
        params.append(start_date)
    if end_date:
        clauses.append("a.date_id <= CAST(? AS DATE)")
        params.append(end_date)
    if cities:
        placeholders = ",".join(["?"] * len(cities))
        clauses.append(f"a.city IN ({placeholders})")
        params.extend(list(cities))
    if restaurant_ids:
        placeholders = ",".join(["?"] * len(restaurant_ids))
        clauses.append(f"a.restaurant_id IN ({placeholders})")
        params.extend(list(restaurant_ids))
    if campaign_ids:
        placeholders = ",".join(["?"] * len(campaign_ids))
        clauses.append(f"a.campaign_id IN ({placeholders})")
        params.extend(list(campaign_ids))
    return " AND ".join(clauses), params


def get_executive_kpis(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    cities: Optional[Sequence[str]] = None,
    restaurant_ids: Optional[Sequence[str]] = None,
    campaign_ids: Optional[Sequence[str]] = None,
    iroas_factor: float = 0.69942,
    inc_orders_per_inr: float = 0.0013205,
) -> Dict[str, Any]:
    """Compute core KPIs across orders and ads without fan-out joins."""
    o_where, o_params = _build_order_where(start_date, end_date, cities, restaurant_ids, campaign_ids)
    a_where, a_params = _build_ad_where(start_date, end_date, cities, restaurant_ids, campaign_ids)

    con = get_connection(read_only=True)
    try:
        ord_row = con.execute(
            f"""
            SELECT
                COUNT(*) AS total_order_attempts,
                COUNT(*) FILTER (WHERE o.is_delivered) AS delivered_orders,
                COUNT(*) FILTER (WHERE o.status = 'cancelled') AS cancelled_orders,
                COUNT(*) FILTER (WHERE o.status = 'payment_failed') AS payment_failed_orders,
                COALESCE(SUM(o.items_value_inr) FILTER (WHERE o.is_delivered), 0.0) AS delivered_gmv_inr,
                COALESCE(SUM(o.items_value_inr), 0.0) AS gross_attempt_gmv_inr,
                COALESCE(SUM(o.net_order_value_inr) FILTER (WHERE o.is_delivered), 0.0) AS net_gmv_inr,
                COALESCE(AVG(o.items_value_inr) FILTER (WHERE o.is_delivered), 0.0) AS aov_inr,
                COUNT(*) FILTER (WHERE o.is_attributed_24h AND o.is_delivered) AS attributed_orders_24h,
                COALESCE(SUM(o.items_value_inr) FILTER (WHERE o.is_attributed_24h AND o.is_delivered), 0.0) AS attributed_gmv_24h_inr
            FROM fact_orders o
            WHERE {o_where}
            """,
            o_params,
        ).fetchone()

        ad_row = con.execute(
            f"""
            SELECT
                COALESCE(SUM(a.impressions), 0) AS impressions,
                COALESCE(SUM(a.viewable_impressions), 0) AS viewable_impressions,
                COALESCE(SUM(a.clicks), 0) AS clicks,
                COALESCE(SUM(a.ad_spend_inr), 0.0) AS ad_spend_inr,
                COALESCE(SUM(a.attributed_orders_24h), 0) AS ad_attr_orders_24h,
                COALESCE(SUM(a.attributed_gmv_24h), 0.0) AS ad_attr_gmv_24h_inr
            FROM fact_ad_daily a
            WHERE {a_where}
            """,
            a_params,
        ).fetchone()
    finally:
        con.close()

    total_attempts, deliv_orders, canc_orders, fail_orders = (
        int(ord_row[0]),
        int(ord_row[1]),
        int(ord_row[2]),
        int(ord_row[3]),
    )
    deliv_gmv = float(ord_row[4])
    gross_gmv = float(ord_row[5])
    net_gmv = float(ord_row[6])
    aov = float(ord_row[7])
    # When campaign filter is used, use ad-side attributed figures so orders match selected campaigns
    if campaign_ids:
        attr_orders = int(ad_row[4])
        attr_gmv = float(ad_row[5])
    else:
        attr_orders = int(ord_row[8])
        attr_gmv = float(ord_row[9])

    impressions = int(ad_row[0])
    viewable_impressions = int(ad_row[1])
    clicks = int(ad_row[2])
    ad_spend = float(ad_row[3])

    ctr = (clicks / impressions) if impressions > 0 else 0.0
    viewable_ctr = (clicks / viewable_impressions) if viewable_impressions > 0 else 0.0
    cvr = (attr_orders / clicks) if clicks > 0 else 0.0
    attributed_roas = (attr_gmv / ad_spend) if ad_spend > 0 else 0.0
    cpc = (ad_spend / clicks) if clicks > 0 else 0.0
    cpo = (ad_spend / attr_orders) if attr_orders > 0 else 0.0

    # Causal incrementality scaled to filtered spend when spend > 0
    inc_gmv = ad_spend * iroas_factor
    inc_orders = ad_spend * inc_orders_per_inr
    inc_roas = (inc_gmv / ad_spend) if ad_spend > 0 else 0.0

    return {
        "total_order_attempts": total_attempts,
        "delivered_orders": deliv_orders,
        "cancelled_orders": canc_orders,
        "payment_failed_orders": fail_orders,
        "delivered_gmv_inr": deliv_gmv,
        "gross_attempt_gmv_inr": gross_gmv,
        "net_gmv_inr": net_gmv,
        "aov_inr": aov,
        "impressions": impressions,
        "viewable_impressions": viewable_impressions,
        "clicks": clicks,
        "ad_spend_inr": ad_spend,
        "attributed_orders_24h": attr_orders,
        "attributed_gmv_24h_inr": attr_gmv,
        "organic_orders": max(deliv_orders - attr_orders, 0),
        "ctr": ctr,
        "viewable_ctr": viewable_ctr,
        "conversion_rate": cvr,
        "attributed_roas": attributed_roas,
        "incremental_roas": inc_roas,
        "incremental_gmv_inr": inc_gmv,
        "incremental_orders": inc_orders,
        "cpc_inr": cpc,
        "cpo_inr": cpo,
    }


def get_weekly_trends(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    cities: Optional[Sequence[str]] = None,
    restaurant_ids: Optional[Sequence[str]] = None,
    campaign_ids: Optional[Sequence[str]] = None,
) -> pd.DataFrame:
    """Return weekly orders, GMV, organic vs attributed orders, and ad performance."""
    o_where, o_params = _build_order_where(start_date, end_date, cities, restaurant_ids, campaign_ids)
    a_where, a_params = _build_ad_where(start_date, end_date, cities, restaurant_ids, campaign_ids)
    con = get_connection(read_only=True)
    try:
        ord_df = con.execute(
            f"""
            SELECT
                o.rel_week,
                MIN(d.week_start_date) AS week_start_date,
                COUNT(*) AS total_attempts,
                COUNT(*) FILTER (WHERE o.is_delivered) AS delivered_orders,
                COUNT(*) FILTER (WHERE o.is_attributed_24h AND o.is_delivered) AS attributed_orders,
                COUNT(*) FILTER (WHERE NOT o.is_attributed_24h AND o.is_delivered) AS organic_orders,
                COUNT(*) FILTER (WHERE o.status = 'cancelled') AS cancelled_orders,
                COUNT(*) FILTER (WHERE o.status = 'payment_failed') AS payment_failed_orders,
                COALESCE(SUM(o.items_value_inr) FILTER (WHERE o.is_delivered), 0.0) AS delivered_gmv_inr,
                COALESCE(SUM(o.items_value_inr) FILTER (WHERE o.is_attributed_24h AND o.is_delivered), 0.0) AS attributed_gmv_inr,
                COALESCE(AVG(o.items_value_inr) FILTER (WHERE o.is_delivered), 0.0) AS aov_inr
            FROM fact_orders o
            JOIN dim_date d ON o.order_date = d.date_id
            WHERE {o_where}
            GROUP BY o.rel_week
            ORDER BY o.rel_week
            """,
            o_params,
        ).df()

        ad_df = con.execute(
            f"""
            SELECT
                a.rel_week,
                COALESCE(SUM(a.impressions), 0) AS impressions,
                COALESCE(SUM(a.clicks), 0) AS clicks,
                COALESCE(SUM(a.ad_spend_inr), 0.0) AS ad_spend_inr,
                COALESCE(SUM(a.attributed_orders_24h), 0) AS camp_attr_orders,
                COALESCE(SUM(a.attributed_gmv_24h), 0.0) AS camp_attr_gmv
            FROM fact_ad_daily a
            WHERE {a_where}
            GROUP BY a.rel_week
            ORDER BY a.rel_week
            """,
            a_params,
        ).df()
    finally:
        con.close()

    df = ord_df.merge(ad_df, on="rel_week", how="left").fillna(0)
    if campaign_ids:
        df["attributed_orders"] = df["camp_attr_orders"]
        df["attributed_gmv_inr"] = df["camp_attr_gmv"]
        df["organic_orders"] = (df["delivered_orders"] - df["attributed_orders"]).clip(lower=0)
    df["ctr"] = df.apply(lambda r: r["clicks"] / r["impressions"] if r["impressions"] > 0 else 0.0, axis=1)
    df["cvr"] = df.apply(lambda r: r["attributed_orders"] / r["clicks"] if r["clicks"] > 0 else 0.0, axis=1)
    df["attributed_roas"] = df.apply(
        lambda r: r["attributed_gmv_inr"] / r["ad_spend_inr"] if r["ad_spend_inr"] > 0 else 0.0, axis=1
    )
    return df


def get_city_performance(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    cities: Optional[Sequence[str]] = None,
    restaurant_ids: Optional[Sequence[str]] = None,
    campaign_ids: Optional[Sequence[str]] = None,
) -> pd.DataFrame:
    """Return city-level GMV, orders, spend, CTR, CVR, CPC, CPO, and attributed ROAS."""
    o_where, o_params = _build_order_where(start_date, end_date, cities, restaurant_ids, campaign_ids)
    a_where, a_params = _build_ad_where(start_date, end_date, cities, restaurant_ids, campaign_ids)
    con = get_connection(read_only=True)
    try:
        ord_df = con.execute(
            f"""
            SELECT
                o.city,
                dc.launch_cohort,
                COUNT(*) AS total_attempts,
                COUNT(*) FILTER (WHERE o.is_delivered) AS delivered_orders,
                COUNT(*) FILTER (WHERE o.is_attributed_24h AND o.is_delivered) AS attributed_orders,
                COALESCE(SUM(o.items_value_inr) FILTER (WHERE o.is_delivered), 0.0) AS delivered_gmv_inr,
                COALESCE(SUM(o.items_value_inr) FILTER (WHERE o.is_attributed_24h AND o.is_delivered), 0.0) AS attributed_gmv_inr,
                COALESCE(AVG(o.items_value_inr) FILTER (WHERE o.is_delivered), 0.0) AS aov_inr
            FROM fact_orders o
            JOIN dim_city dc ON o.city = dc.city
            WHERE {o_where}
            GROUP BY o.city, dc.launch_cohort
            """,
            o_params,
        ).df()

        ad_df = con.execute(
            f"""
            SELECT
                a.city,
                COALESCE(SUM(a.impressions), 0) AS impressions,
                COALESCE(SUM(a.viewable_impressions), 0) AS viewable_impressions,
                COALESCE(SUM(a.clicks), 0) AS clicks,
                COALESCE(SUM(a.ad_spend_inr), 0.0) AS ad_spend_inr,
                COALESCE(SUM(a.attributed_orders_24h), 0) AS camp_attr_orders,
                COALESCE(SUM(a.attributed_gmv_24h), 0.0) AS camp_attr_gmv
            FROM fact_ad_daily a
            WHERE {a_where}
            GROUP BY a.city
            """,
            a_params,
        ).df()
    finally:
        con.close()

    df = ord_df.merge(ad_df, on="city", how="left").fillna(0)
    if campaign_ids:
        df["attributed_orders"] = df["camp_attr_orders"]
        df["attributed_gmv_inr"] = df["camp_attr_gmv"]
    df["ctr"] = df.apply(lambda r: r["clicks"] / r["impressions"] if r["impressions"] > 0 else 0.0, axis=1)
    df["cvr"] = df.apply(lambda r: r["attributed_orders"] / r["clicks"] if r["clicks"] > 0 else 0.0, axis=1)
    df["cpc_inr"] = df.apply(lambda r: r["ad_spend_inr"] / r["clicks"] if r["clicks"] > 0 else 0.0, axis=1)
    df["cpo_inr"] = df.apply(
        lambda r: r["ad_spend_inr"] / r["attributed_orders"] if r["attributed_orders"] > 0 else 0.0, axis=1
    )
    df["attributed_roas"] = df.apply(
        lambda r: r["attributed_gmv_inr"] / r["ad_spend_inr"] if r["ad_spend_inr"] > 0 else 0.0, axis=1
    )
    return df.sort_values("attributed_roas", ascending=False).reset_index(drop=True)


def get_campaign_performance(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    cities: Optional[Sequence[str]] = None,
    restaurant_ids: Optional[Sequence[str]] = None,
    campaign_ids: Optional[Sequence[str]] = None,
) -> pd.DataFrame:
    """Return campaign-level performance with budget utilization and efficiency tier."""
    a_where, a_params = _build_ad_where(start_date, end_date, cities, restaurant_ids, campaign_ids)
    con = get_connection(read_only=True)
    try:
        df = con.execute(
            f"""
            SELECT
                c.campaign_id,
                c.restaurant_id,
                r.name AS restaurant_name,
                c.city,
                c.cuisine,
                r.rating,
                r.rating_band,
                c.objective,
                c.start_date,
                c.end_date,
                c.duration_days,
                c.cpc_bid_inr,
                c.daily_budget_inr,
                c.planned_budget_inr,
                COUNT(DISTINCT a.date_id) AS active_days,
                COALESCE(SUM(a.impressions), 0) AS impressions,
                COALESCE(SUM(a.viewable_impressions), 0) AS viewable_impressions,
                COALESCE(SUM(a.clicks), 0) AS clicks,
                COALESCE(SUM(a.ad_spend_inr), 0.0) AS ad_spend_inr,
                COALESCE(SUM(a.attributed_orders_24h), 0) AS attributed_orders_24h,
                COALESCE(SUM(a.attributed_gmv_24h), 0.0) AS attributed_gmv_24h_inr
            FROM dim_campaign c
            JOIN dim_restaurant r ON c.restaurant_id = r.restaurant_id
            LEFT JOIN fact_ad_daily a ON c.campaign_id = a.campaign_id AND ({a_where})
            GROUP BY 1,2,3,4,5,6,7,8,9,10,11,12,13,14
            HAVING COALESCE(SUM(a.clicks), 0) > 0 OR COALESCE(SUM(a.impressions), 0) > 0
            ORDER BY ad_spend_inr DESC
            """,
            a_params,
        ).df()
    finally:
        con.close()

    df["ctr"] = df.apply(lambda r: r["clicks"] / r["impressions"] if r["impressions"] > 0 else 0.0, axis=1)
    df["cvr"] = df.apply(
        lambda r: r["attributed_orders_24h"] / r["clicks"] if r["clicks"] > 0 else 0.0, axis=1
    )
    df["cpc_inr"] = df.apply(lambda r: r["ad_spend_inr"] / r["clicks"] if r["clicks"] > 0 else 0.0, axis=1)
    df["cpo_inr"] = df.apply(
        lambda r: r["ad_spend_inr"] / r["attributed_orders_24h"] if r["attributed_orders_24h"] > 0 else 0.0,
        axis=1,
    )
    df["attributed_roas"] = df.apply(
        lambda r: r["attributed_gmv_24h_inr"] / r["ad_spend_inr"] if r["ad_spend_inr"] > 0 else 0.0,
        axis=1,
    )
    df["budget_utilization"] = df.apply(
        lambda r: r["ad_spend_inr"] / (r["daily_budget_inr"] * max(r["active_days"], 1))
        if r["daily_budget_inr"] > 0
        else 0.0,
        axis=1,
    )
    df["planned_budget_utilization"] = df.apply(
        lambda r: r["ad_spend_inr"] / r["planned_budget_inr"] if r["planned_budget_inr"] > 0 else 0.0,
        axis=1,
    )
    spend_median = df["ad_spend_inr"].median() if len(df) else 0.0
    roas_median = df["attributed_roas"].median() if len(df) else 0.0

    def _classify(r: pd.Series) -> str:
        if r["attributed_roas"] >= 3.5:
            return "Top Performer"
        if r["ad_spend_inr"] >= spend_median and r["attributed_roas"] < 2.5:
            return "High-Spend Low-Return"
        if r["attributed_roas"] < roas_median:
            return "Underperforming"
        return "Moderate"

    df["performance_tier"] = df.apply(_classify, axis=1)
    return df


def get_attribution_sensitivity() -> pd.DataFrame:
    """Compute ROAS and attributed orders across candidate attribution windows."""
    con = get_connection(read_only=True)
    try:
        spend = float(con.execute("SELECT SUM(cost_inr) FROM fact_ad_clicks").fetchone()[0])
        rows = []
        for label, hours in [
            ("1 hour", 1),
            ("6 hours", 6),
            ("12 hours", 12),
            ("24 hours (Primary)", 24),
            ("48 hours", 48),
            ("72 hours", 72),
            ("7 days", 168),
        ]:
            sec = hours * 3600
            r = con.execute(
                f"""
                SELECT
                    COUNT(*) FILTER (WHERE is_attributed_anytime AND click_to_order_seconds <= {sec}) AS orders_all,
                    COUNT(*) FILTER (WHERE is_attributed_anytime AND click_to_order_seconds <= {sec} AND is_delivered) AS orders_deliv,
                    COALESCE(SUM(items_value_inr) FILTER (WHERE is_attributed_anytime AND click_to_order_seconds <= {sec} AND is_delivered), 0.0) AS gmv_deliv
                FROM fact_orders
                """
            ).fetchone()
            rows.append(
                {
                    "window": label,
                    "hours": hours,
                    "attributed_orders_all": int(r[0]),
                    "attributed_orders_delivered": int(r[1]),
                    "attributed_gmv_delivered_inr": float(r[2]),
                    "attributed_roas": float(r[2]) / spend if spend > 0 else 0.0,
                }
            )
    finally:
        con.close()
    return pd.DataFrame(rows)
