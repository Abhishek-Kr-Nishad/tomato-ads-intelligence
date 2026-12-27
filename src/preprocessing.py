"""Data cleaning specifications and DuckDB data quality verification suite."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

import duckdb

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"

CITY_ALIASES: Dict[str, str] = {
    "Bangalore": "Bengaluru",
    "Bombay": "Mumbai",
    "Calcutta": "Kolkata",
    "New Delhi": "Delhi",
}

EARLY_LAUNCH_CITIES = ("Bengaluru", "Hyderabad", "Pune", "Chennai")
LATE_LAUNCH_CITIES = ("Mumbai", "Delhi", "Kolkata", "Ahmedabad", "Jaipur")
ALL_CITIES = EARLY_LAUNCH_CITIES + LATE_LAUNCH_CITIES

EARLY_LAUNCH_DATE = "2026-06-01"
LATE_LAUNCH_DATE = "2026-07-27"
DATASET_START_DATE = "2026-04-06"
DATASET_END_DATE = "2026-10-04"


def run_data_quality_audit(con: duckdb.DuckDBPyConnection, raw_dir: Path) -> Dict[str, Any]:
    """Run comprehensive data quality checks comparing raw CSVs vs cleaned star schema."""
    raw_path = raw_dir.as_posix()

    raw_orders_cnt = con.execute(
        f"SELECT COUNT(*), COUNT(DISTINCT order_id) FROM read_csv_auto('{raw_path}/orders.csv', header=true)"
    ).fetchone()
    raw_clicks_cnt = con.execute(
        f"SELECT COUNT(*), COUNT(DISTINCT click_id) FROM read_csv_auto('{raw_path}/ad_clicks.csv', header=true)"
    ).fetchone()
    raw_impr_cnt = con.execute(
        f"SELECT COUNT(*) FROM read_csv_auto('{raw_path}/ad_impressions.csv', header=true)"
    ).fetchone()[0]
    raw_camp_cnt = con.execute(
        f"SELECT COUNT(*) FROM read_csv_auto('{raw_path}/campaigns.csv', header=true)"
    ).fetchone()[0]
    raw_rest_cnt = con.execute(
        f"SELECT COUNT(*) FROM read_csv_auto('{raw_path}/restaurants.csv', header=true)"
    ).fetchone()[0]
    raw_sess_cnt = con.execute(
        f"SELECT COUNT(*) FROM read_csv_auto('{raw_path}/sessions.csv', header=true)"
    ).fetchone()[0]
    raw_cal_cnt = con.execute(
        f"SELECT COUNT(*) FROM read_csv_auto('{raw_path}/calendar.csv', header=true, types={{'is_festival': 'VARCHAR'}})"
    ).fetchone()[0]

    alias_rows = con.execute(
        f"""
        SELECT city, COUNT(*) AS cnt
        FROM read_csv_auto('{raw_path}/orders.csv', header=true)
        WHERE city IN ('Bangalore', 'Bombay', 'Calcutta', 'New Delhi')
        GROUP BY city
        """
    ).fetchall()

    # Check cleaned star schema integrity
    checks = {
        "pk_unique_orders": con.execute(
            "SELECT COUNT(*) = COUNT(DISTINCT order_id) FROM fact_orders"
        ).fetchone()[0],
        "pk_unique_clicks": con.execute(
            "SELECT COUNT(*) = COUNT(DISTINCT click_id) FROM fact_ad_clicks"
        ).fetchone()[0],
        "pk_unique_restaurants": con.execute(
            "SELECT COUNT(*) = COUNT(DISTINCT restaurant_id) FROM dim_restaurant"
        ).fetchone()[0],
        "pk_unique_campaigns": con.execute(
            "SELECT COUNT(*) = COUNT(DISTINCT campaign_id) FROM dim_campaign"
        ).fetchone()[0],
        "pk_unique_impressions": con.execute(
            "SELECT COUNT(*) = COUNT(DISTINCT (campaign_id || '|' || CAST(date_id AS VARCHAR))) FROM fact_ad_impressions"
        ).fetchone()[0],
        "not_null_orders_critical": con.execute(
            """
            SELECT COUNT(*) = 0 FROM fact_orders
            WHERE order_id IS NULL OR restaurant_id IS NULL OR city IS NULL
               OR order_ts IS NULL OR items_value_inr IS NULL OR status IS NULL
            """
        ).fetchone()[0],
        "not_null_clicks_critical": con.execute(
            """
            SELECT COUNT(*) = 0 FROM fact_ad_clicks
            WHERE click_id IS NULL OR restaurant_id IS NULL OR customer_id IS NULL
               OR campaign_id IS NULL OR click_ts IS NULL OR cost_inr IS NULL
            """
        ).fetchone()[0],
        "fk_orders_to_restaurants": con.execute(
            "SELECT COUNT(*) = 0 FROM fact_orders o LEFT JOIN dim_restaurant r ON o.restaurant_id = r.restaurant_id WHERE r.restaurant_id IS NULL"
        ).fetchone()[0],
        "fk_orders_to_cities": con.execute(
            "SELECT COUNT(*) = 0 FROM fact_orders o LEFT JOIN dim_city c ON o.city = c.city WHERE c.city IS NULL"
        ).fetchone()[0],
        "fk_clicks_to_campaigns": con.execute(
            "SELECT COUNT(*) = 0 FROM fact_ad_clicks k LEFT JOIN dim_campaign c ON k.campaign_id = c.campaign_id WHERE c.campaign_id IS NULL"
        ).fetchone()[0],
        "fk_impressions_to_campaigns": con.execute(
            "SELECT COUNT(*) = 0 FROM fact_ad_impressions i LEFT JOIN dim_campaign c ON i.campaign_id = c.campaign_id WHERE c.campaign_id IS NULL"
        ).fetchone()[0],
        "valid_order_date_range": con.execute(
            f"SELECT MIN(order_date) >= DATE '{DATASET_START_DATE}' AND MAX(order_date) <= DATE '{DATASET_END_DATE}' FROM fact_orders"
        ).fetchone()[0],
        "non_negative_ad_spend": con.execute(
            "SELECT COUNT(*) = 0 FROM fact_ad_clicks WHERE cost_inr <= 0"
        ).fetchone()[0],
        "valid_order_amounts": con.execute(
            "SELECT COUNT(*) = 0 FROM fact_orders WHERE items_value_inr <= 0 OR delivery_fee_inr < 0 OR discount_inr < 0"
        ).fetchone()[0],
        "valid_viewable_impressions": con.execute(
            "SELECT COUNT(*) = 0 FROM fact_ad_impressions WHERE viewable_impressions > impressions OR impressions <= 0 OR viewable_impressions < 0"
        ).fetchone()[0],
    }

    null_cust_orders = con.execute(
        "SELECT COUNT(*) FROM fact_orders WHERE customer_id IS NULL"
    ).fetchone()[0]
    pre_window_clicks = con.execute(
        "SELECT COUNT(*), ROUND(SUM(cost_inr), 2) FROM fact_ad_clicks WHERE NOT is_in_campaign_window"
    ).fetchone()
    pre_window_impr = con.execute(
        "SELECT COUNT(*), SUM(impressions) FROM fact_ad_impressions WHERE NOT is_in_campaign_window"
    ).fetchone()
    overspend_days = con.execute(
        """
        SELECT COUNT(*) FROM (
            SELECT campaign_id, click_date, SUM(cost_inr) AS s, MAX(c.daily_budget_inr) AS b
            FROM fact_ad_clicks k JOIN dim_campaign c USING (campaign_id)
            GROUP BY 1, 2 HAVING s > b
        )
        """
    ).fetchone()[0]

    total_raw_rows = (
        int(raw_orders_cnt[0])
        + int(raw_clicks_cnt[0])
        + int(raw_impr_cnt)
        + int(raw_camp_cnt)
        + int(raw_rest_cnt)
        + int(raw_sess_cnt)
        + int(raw_cal_cnt)
    )

    report: Dict[str, Any] = {
        "raw_row_counts": {
            "orders.csv": int(raw_orders_cnt[0]),
            "ad_clicks.csv": int(raw_clicks_cnt[0]),
            "ad_impressions.csv": int(raw_impr_cnt),
            "campaigns.csv": int(raw_camp_cnt),
            "restaurants.csv": int(raw_rest_cnt),
            "sessions.csv": int(raw_sess_cnt),
            "calendar.csv": int(raw_cal_cnt),
            "total_raw_rows": total_raw_rows,
        },
        "clean_row_counts": {
            "fact_orders": int(con.execute("SELECT COUNT(*) FROM fact_orders").fetchone()[0]),
            "fact_ad_clicks": int(con.execute("SELECT COUNT(*) FROM fact_ad_clicks").fetchone()[0]),
            "fact_ad_impressions": int(con.execute("SELECT COUNT(*) FROM fact_ad_impressions").fetchone()[0]),
            "dim_campaign": int(con.execute("SELECT COUNT(*) FROM dim_campaign").fetchone()[0]),
            "dim_restaurant": int(con.execute("SELECT COUNT(*) FROM dim_restaurant").fetchone()[0]),
            "fact_sessions": int(con.execute("SELECT COUNT(*) FROM fact_sessions").fetchone()[0]),
            "dim_calendar": int(con.execute("SELECT COUNT(*) FROM dim_calendar").fetchone()[0]),
        },
        "anomalies_detected_and_remediated": {
            "duplicate_order_rows_removed": int(raw_orders_cnt[0] - raw_orders_cnt[1]),
            "city_alias_orders_normalized": {k: int(v) for k, v in alias_rows},
            "orders_with_null_customer_id": int(null_cust_orders),
            "pre_campaign_window_clicks": {
                "count": int(pre_window_clicks[0]),
                "spend_inr": float(pre_window_clicks[1] or 0.0),
            },
            "pre_campaign_window_impressions": {
                "campaign_days": int(pre_window_impr[0]),
                "impressions": int(pre_window_impr[1] or 0),
            },
            "daily_budget_soft_cap_overspend_campaign_days": int(overspend_days),
        },
        "quality_assertions": {k: bool(v) for k, v in checks.items()},
        "all_checks_passed": bool(all(checks.values())),
    }

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    with open(PROCESSED_DIR / "data_quality_report.json", "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)
    return report
