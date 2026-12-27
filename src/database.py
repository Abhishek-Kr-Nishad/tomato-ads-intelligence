"""DuckDB star-schema builder, query runner, and connection manager."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

import duckdb
import pandas as pd

from src.ingestion import ensure_raw_data
from src.preprocessing import run_data_quality_audit

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / os.getenv("DUCKDB_PATH", "database/tomato_ads.duckdb")
SCHEMA_SQL_PATH = PROJECT_ROOT / "sql" / "schema.sql"


def build_database(db_path: Path = DEFAULT_DB_PATH, force_rebuild: bool = False) -> Path:
    """Build the DuckDB analytical star schema from raw CSVs."""
    if db_path.exists() and not force_rebuild:
        return db_path

    raw_dir = ensure_raw_data()
    raw_posix = raw_dir.as_posix()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    tmp_path = db_path.with_suffix(".duckdb.tmp")
    if tmp_path.exists():
        tmp_path.unlink()

    con = duckdb.connect(str(tmp_path))
    try:
        con.execute("SET memory_limit='600MB'")
        con.execute("SET preserve_insertion_order=false")
        ddl_sql = SCHEMA_SQL_PATH.read_text(encoding="utf-8")
        con.execute(ddl_sql)

        # Stage calendar safely (avoid boolean CSV pushdown issues)
        con.execute(
            f"""
            CREATE TEMP TABLE stg_calendar AS
            SELECT
                CAST(date AS DATE) AS date_id,
                city,
                CAST(rain_mm AS DOUBLE) AS rain_mm,
                (LOWER(is_festival) = 'true') AS is_festival,
                NULLIF(TRIM(festival_name), '') AS festival_name
            FROM read_csv_auto('{raw_posix}/calendar.csv', header=true, types={{'is_festival': 'VARCHAR'}})
            """
        )

        # 1. dim_city
        con.execute(
            """
            INSERT INTO dim_city
            SELECT * FROM (VALUES
                ('Bengaluru', DATE '2026-06-01', 'Early (Jun 1)', 9, TRUE),
                ('Hyderabad', DATE '2026-06-01', 'Early (Jun 1)', 9, TRUE),
                ('Pune',      DATE '2026-06-01', 'Early (Jun 1)', 9, TRUE),
                ('Chennai',   DATE '2026-06-01', 'Early (Jun 1)', 9, TRUE),
                ('Mumbai',    DATE '2026-07-27', 'Late (Jul 27)', 17, FALSE),
                ('Delhi',     DATE '2026-07-27', 'Late (Jul 27)', 17, FALSE),
                ('Kolkata',   DATE '2026-07-27', 'Late (Jul 27)', 17, FALSE),
                ('Ahmedabad', DATE '2026-07-27', 'Late (Jul 27)', 17, FALSE),
                ('Jaipur',    DATE '2026-07-27', 'Late (Jul 27)', 17, FALSE)
            ) AS t(city, launch_date, launch_cohort, launch_week, is_early_cohort)
            """
        )

        # 2. dim_date (182 days = 26 exact Mon-Sun weeks from 2026-04-06 to 2026-10-04)
        con.execute(
            """
            INSERT INTO dim_date
            SELECT DISTINCT
                date_id,
                CAST(FLOOR((date_id - DATE '2026-04-06') / 7) + 1 AS INTEGER) AS rel_week,
                CAST(EXTRACT('week' FROM date_id) AS INTEGER) AS iso_week,
                STRFTIME(date_id, '%Y-%m') AS year_month,
                CAST(EXTRACT('isodow' FROM date_id) AS INTEGER) AS day_of_week,
                STRFTIME(date_id, '%A') AS day_name,
                EXTRACT('isodow' FROM date_id) IN (6, 7) AS is_weekend,
                DATE '2026-04-06' + CAST(FLOOR((date_id - DATE '2026-04-06') / 7) * 7 AS INTEGER) AS week_start_date,
                DATE '2026-04-06' + CAST(FLOOR((date_id - DATE '2026-04-06') / 7) * 7 + 6 AS INTEGER) AS week_end_date
            FROM stg_calendar
            ORDER BY date_id
            """
        )

        # 3. dim_restaurant
        con.execute(
            f"""
            INSERT INTO dim_restaurant
            WITH raw_r AS (
                SELECT * FROM read_csv_auto('{raw_posix}/restaurants.csv', header=true)
            ),
            adopters AS (
                SELECT DISTINCT restaurant_id
                FROM read_csv_auto('{raw_posix}/campaigns.csv', header=true)
            )
            SELECT
                r.restaurant_id,
                r.name,
                r.city,
                r.cuisine,
                CAST(r.rating AS DOUBLE) AS rating,
                CASE
                    WHEN r.rating >= 4.2 THEN 'High (>=4.2)'
                    WHEN r.rating >= 3.8 THEN 'Mid (3.8-4.1)'
                    ELSE 'Low (<=3.7)'
                END AS rating_band,
                CAST(r.avg_item_price AS INTEGER) AS avg_item_price,
                CAST(r.onboarded_at AS DATE) AS onboarded_at,
                (a.restaurant_id IS NOT NULL) AS ever_ran_boost,
                dc.launch_cohort,
                dc.launch_date AS city_launch_date
            FROM raw_r r
            JOIN dim_city dc ON r.city = dc.city
            LEFT JOIN adopters a ON r.restaurant_id = a.restaurant_id
            """
        )

        # 4. dim_campaign
        con.execute(
            f"""
            INSERT INTO dim_campaign
            SELECT
                c.campaign_id,
                c.restaurant_id,
                r.city,
                r.cuisine,
                CAST(c.start_date AS DATE) AS start_date,
                CAST(c.end_date AS DATE) AS end_date,
                CAST(DATE_DIFF('day', CAST(c.start_date AS DATE), CAST(c.end_date AS DATE)) + 1 AS INTEGER) AS duration_days,
                CAST(c.cpc_bid_inr AS DOUBLE) AS cpc_bid_inr,
                CAST(c.daily_budget_inr AS INTEGER) AS daily_budget_inr,
                CAST((DATE_DIFF('day', CAST(c.start_date AS DATE), CAST(c.end_date AS DATE)) + 1) * c.daily_budget_inr AS DOUBLE) AS planned_budget_inr,
                c.objective,
                r.launch_cohort
            FROM read_csv_auto('{raw_posix}/campaigns.csv', header=true) c
            JOIN dim_restaurant r ON c.restaurant_id = r.restaurant_id
            """
        )

        # 5. dim_calendar
        con.execute(
            """
            INSERT INTO dim_calendar
            SELECT
                c.date_id,
                c.city,
                d.rel_week,
                c.rain_mm,
                (c.rain_mm >= 15.0) AS is_heavy_rain,
                c.is_festival,
                c.festival_name
            FROM stg_calendar c
            JOIN dim_date d ON c.date_id = d.date_id
            """
        )

        # 6. fact_sessions
        con.execute(
            f"""
            INSERT INTO fact_sessions
            SELECT
                s.city,
                CAST(s.date AS DATE) AS date_id,
                d.rel_week,
                s.platform,
                s.app_version,
                CAST(s.sessions AS INTEGER) AS sessions
            FROM read_csv_auto('{raw_posix}/sessions.csv', header=true) s
            JOIN dim_date d ON CAST(s.date AS DATE) = d.date_id
            """
        )

        # 7. fact_ad_impressions
        con.execute(
            f"""
            INSERT INTO fact_ad_impressions
            SELECT
                i.campaign_id,
                c.restaurant_id,
                c.city,
                CAST(i.date AS DATE) AS date_id,
                d.rel_week,
                CAST(i.impressions AS INTEGER) AS impressions,
                CAST(i.viewable_impressions AS INTEGER) AS viewable_impressions,
                (CAST(i.date AS DATE) BETWEEN c.start_date AND c.end_date) AS is_in_campaign_window
            FROM read_csv_auto('{raw_posix}/ad_impressions.csv', header=true) i
            JOIN dim_campaign c ON i.campaign_id = c.campaign_id
            JOIN dim_date d ON CAST(i.date AS DATE) = d.date_id
            """
        )

        # 8. fact_ad_clicks
        con.execute(
            f"""
            INSERT INTO fact_ad_clicks
            SELECT
                k.click_id,
                k.restaurant_id,
                k.customer_id,
                c.city,
                CAST(k.click_ts AS TIMESTAMP) AS click_ts,
                CAST(k.click_ts AS DATE) AS click_date,
                d.rel_week,
                k.campaign_id,
                CAST(k.cost_inr AS DOUBLE) AS cost_inr,
                k.platform,
                (CAST(k.click_ts AS DATE) BETWEEN c.start_date AND c.end_date) AS is_in_campaign_window
            FROM read_csv_auto('{raw_posix}/ad_clicks.csv', header=true) k
            JOIN dim_campaign c ON k.campaign_id = c.campaign_id
            JOIN dim_date d ON CAST(k.click_ts AS DATE) = d.date_id
            """
        )

        # 9. fact_orders (deduplicated + canonical city + 24h/48h/7d/anytime last-click attribution)
        con.execute(
            f"""
            INSERT INTO fact_orders
            WITH dedup_orders AS (
                SELECT DISTINCT ON (order_id)
                    order_id,
                    restaurant_id,
                    NULLIF(TRIM(customer_id), '') AS customer_id,
                    CASE TRIM(city)
                        WHEN 'Bangalore' THEN 'Bengaluru'
                        WHEN 'Bombay' THEN 'Mumbai'
                        WHEN 'Calcutta' THEN 'Kolkata'
                        WHEN 'New Delhi' THEN 'Delhi'
                        ELSE TRIM(city)
                    END AS city,
                    CAST(order_ts AS TIMESTAMP) AS order_ts,
                    CAST(order_ts AS DATE) AS order_date,
                    platform,
                    app_version,
                    payment_method,
                    CAST(items_value_inr AS DOUBLE) AS items_value_inr,
                    CAST(delivery_fee_inr AS INTEGER) AS delivery_fee_inr,
                    CAST(discount_inr AS DOUBLE) AS discount_inr,
                    status
                FROM read_csv_auto('{raw_posix}/orders.csv', header=true)
                ORDER BY order_id, customer_id NULLS LAST, city
            ),
            last_click AS (
                SELECT DISTINCT ON (o.order_id)
                    o.order_id,
                    k.click_id AS attributed_click_id,
                    k.campaign_id AS attributed_campaign_id,
                    (epoch(o.order_ts) - epoch(k.click_ts)) AS click_to_order_seconds
                FROM dedup_orders o
                JOIN fact_ad_clicks k
                  ON o.customer_id = k.customer_id
                 AND o.restaurant_id = k.restaurant_id
                 AND k.click_ts <= o.order_ts
                ORDER BY o.order_id, k.click_ts DESC, k.click_id DESC
            )
            SELECT
                o.order_id,
                o.restaurant_id,
                o.customer_id,
                o.city,
                o.order_ts,
                o.order_date,
                d.rel_week,
                o.platform,
                o.app_version,
                o.payment_method,
                o.items_value_inr,
                o.delivery_fee_inr,
                o.discount_inr,
                (o.items_value_inr + o.delivery_fee_inr - o.discount_inr) AS net_order_value_inr,
                o.status,
                (o.status = 'delivered') AS is_delivered,
                lc.attributed_click_id,
                lc.attributed_campaign_id,
                lc.click_to_order_seconds,
                COALESCE(lc.click_to_order_seconds <= 86400, FALSE) AS is_attributed_24h,
                COALESCE(lc.click_to_order_seconds <= 172800, FALSE) AS is_attributed_48h,
                COALESCE(lc.click_to_order_seconds <= 604800, FALSE) AS is_attributed_7d,
                (lc.attributed_click_id IS NOT NULL) AS is_attributed_anytime,
                (o.order_date >= dc.launch_date) AS is_post_city_launch
            FROM dedup_orders o
            JOIN dim_date d ON o.order_date = d.date_id
            JOIN dim_city dc ON o.city = dc.city
            LEFT JOIN last_click lc ON o.order_id = lc.order_id
            """
        )

        # 10. fact_ad_daily (campaign x date pre-aggregated non-fan-out table)
        con.execute(
            """
            INSERT INTO fact_ad_daily
            WITH imp AS (
                SELECT campaign_id, date_id, SUM(impressions) AS impressions, SUM(viewable_impressions) AS viewable_impressions
                FROM fact_ad_impressions
                GROUP BY 1, 2
            ),
            clk AS (
                SELECT campaign_id, click_date AS date_id, COUNT(*) AS clicks, SUM(cost_inr) AS ad_spend_inr
                FROM fact_ad_clicks
                GROUP BY 1, 2
            ),
            attr AS (
                SELECT
                    attributed_campaign_id AS campaign_id,
                    order_date AS date_id,
                    COUNT(*) FILTER (WHERE is_attributed_24h AND is_delivered) AS attributed_orders_24h,
                    SUM(items_value_inr) FILTER (WHERE is_attributed_24h AND is_delivered) AS attributed_gmv_24h
                FROM fact_orders
                WHERE attributed_campaign_id IS NOT NULL
                GROUP BY 1, 2
            ),
            keys AS (
                SELECT campaign_id, date_id FROM imp
                UNION
                SELECT campaign_id, date_id FROM clk
                UNION
                SELECT campaign_id, date_id FROM attr
            )
            SELECT
                k.campaign_id,
                c.restaurant_id,
                c.city,
                c.cuisine,
                c.objective,
                k.date_id,
                d.rel_week,
                COALESCE(i.impressions, 0) AS impressions,
                COALESCE(i.viewable_impressions, 0) AS viewable_impressions,
                COALESCE(ck.clicks, 0) AS clicks,
                COALESCE(ck.ad_spend_inr, 0.0) AS ad_spend_inr,
                c.daily_budget_inr,
                COALESCE(a.attributed_orders_24h, 0) AS attributed_orders_24h,
                COALESCE(a.attributed_gmv_24h, 0.0) AS attributed_gmv_24h
            FROM keys k
            JOIN dim_campaign c ON k.campaign_id = c.campaign_id
            JOIN dim_date d ON k.date_id = d.date_id
            LEFT JOIN imp i ON k.campaign_id = i.campaign_id AND k.date_id = i.date_id
            LEFT JOIN clk ck ON k.campaign_id = ck.campaign_id AND k.date_id = ck.date_id
            LEFT JOIN attr a ON k.campaign_id = a.campaign_id AND k.date_id = a.date_id
            """
        )

        # 11. mart_restaurant_weekly (1,080 x 26 = 28,080 rows)
        con.execute(
            """
            INSERT INTO mart_restaurant_weekly
            WITH weeks AS (
                SELECT DISTINCT rel_week, week_start_date FROM dim_date
            ),
            cal_wk AS (
                SELECT city, rel_week, SUM(rain_mm) AS sum_rain_mm, SUM(CAST(is_festival AS INTEGER)) AS festival_days
                FROM dim_calendar
                GROUP BY 1, 2
            ),
            ord_wk AS (
                SELECT
                    restaurant_id,
                    rel_week,
                    COUNT(*) AS total_orders,
                    COUNT(*) FILTER (WHERE is_delivered) AS delivered_orders,
                    COUNT(*) FILTER (WHERE status = 'cancelled') AS cancelled_orders,
                    COUNT(*) FILTER (WHERE status = 'payment_failed') AS payment_failed_orders,
                    COALESCE(SUM(items_value_inr) FILTER (WHERE is_delivered), 0.0) AS delivered_gmv_inr,
                    COALESCE(SUM(items_value_inr), 0.0) AS all_orders_gmv_inr,
                    COUNT(*) FILTER (WHERE is_attributed_24h AND is_delivered) AS attributed_orders_24h,
                    COALESCE(SUM(items_value_inr) FILTER (WHERE is_attributed_24h AND is_delivered), 0.0) AS attributed_gmv_24h_inr
                FROM fact_orders
                GROUP BY 1, 2
            ),
            ad_wk AS (
                SELECT
                    restaurant_id,
                    rel_week,
                    SUM(impressions) AS impressions,
                    SUM(clicks) AS clicks,
                    SUM(ad_spend_inr) AS ad_spend_inr
                FROM fact_ad_daily
                GROUP BY 1, 2
            )
            SELECT
                r.restaurant_id,
                r.name,
                r.city,
                r.cuisine,
                r.rating,
                r.rating_band,
                r.ever_ran_boost,
                r.launch_cohort,
                dc.is_early_cohort,
                w.rel_week,
                w.week_start_date,
                (w.rel_week >= dc.launch_week) AS is_city_post_launch,
                (COALESCE(ad.clicks, 0) > 0 OR COALESCE(ad.impressions, 0) > 0) AS is_campaign_active,
                COALESCE(o.total_orders, 0) AS total_orders,
                COALESCE(o.delivered_orders, 0) AS delivered_orders,
                COALESCE(o.cancelled_orders, 0) AS cancelled_orders,
                COALESCE(o.payment_failed_orders, 0) AS payment_failed_orders,
                COALESCE(o.delivered_gmv_inr, 0.0) AS delivered_gmv_inr,
                COALESCE(o.all_orders_gmv_inr, 0.0) AS all_orders_gmv_inr,
                COALESCE(o.attributed_orders_24h, 0) AS attributed_orders_24h,
                COALESCE(o.attributed_gmv_24h_inr, 0.0) AS attributed_gmv_24h_inr,
                COALESCE(ad.impressions, 0) AS impressions,
                COALESCE(ad.clicks, 0) AS clicks,
                COALESCE(ad.ad_spend_inr, 0.0) AS ad_spend_inr,
                cw.sum_rain_mm,
                cw.festival_days
            FROM dim_restaurant r
            JOIN dim_city dc ON r.city = dc.city
            CROSS JOIN weeks w
            JOIN cal_wk cw ON r.city = cw.city AND w.rel_week = cw.rel_week
            LEFT JOIN ord_wk o ON r.restaurant_id = o.restaurant_id AND w.rel_week = o.rel_week
            LEFT JOIN ad_wk ad ON r.restaurant_id = ad.restaurant_id AND w.rel_week = ad.rel_week
            """
        )

        # 12. mart_city_weekly (9 x 26 = 234 rows)
        con.execute(
            """
            INSERT INTO mart_city_weekly
            WITH sess_wk AS (
                SELECT city, rel_week, SUM(sessions) AS sessions
                FROM fact_sessions
                GROUP BY 1, 2
            )
            SELECT
                m.city,
                MAX(m.launch_cohort) AS launch_cohort,
                BOOL_OR(m.is_early_cohort) AS is_early_cohort,
                dc.launch_week,
                (m.rel_week >= dc.launch_week) AS is_treated_week,
                m.rel_week,
                MAX(m.week_start_date) AS week_start_date,
                MAX(sw.sessions) AS sessions,
                SUM(m.total_orders) AS total_orders,
                SUM(m.delivered_orders) AS delivered_orders,
                SUM(m.cancelled_orders) AS cancelled_orders,
                SUM(m.payment_failed_orders) AS payment_failed_orders,
                SUM(m.delivered_gmv_inr) AS delivered_gmv_inr,
                SUM(m.all_orders_gmv_inr) AS all_orders_gmv_inr,
                SUM(m.attributed_orders_24h) AS attributed_orders_24h,
                SUM(m.attributed_gmv_24h_inr) AS attributed_gmv_24h_inr,
                SUM(m.impressions) AS impressions,
                SUM(m.clicks) AS clicks,
                SUM(m.ad_spend_inr) AS ad_spend_inr,
                MAX(m.sum_rain_mm) AS sum_rain_mm,
                MAX(m.festival_days) AS festival_days
            FROM mart_restaurant_weekly m
            JOIN dim_city dc ON m.city = dc.city
            JOIN sess_wk sw ON m.city = sw.city AND m.rel_week = sw.rel_week
            GROUP BY m.city, dc.launch_week, m.rel_week
            ORDER BY m.city, m.rel_week
            """
        )

        # Helpful secondary indexes
        con.execute("CREATE INDEX idx_orders_rest_week ON fact_orders (restaurant_id, rel_week)")
        con.execute("CREATE INDEX idx_orders_city_week ON fact_orders (city, rel_week)")
        con.execute("CREATE INDEX idx_clicks_camp_date ON fact_ad_clicks (campaign_id, click_date)")

        report = run_data_quality_audit(con, raw_dir)
        if not report["all_checks_passed"]:
            raise RuntimeError(f"Data quality checks failed: {report['quality_assertions']}")
    finally:
        con.close()

    if db_path.exists():
        db_path.unlink()
    tmp_path.rename(db_path)
    return db_path


def get_connection(read_only: bool = True, db_path: Optional[Path] = None) -> duckdb.DuckDBPyConnection:
    """Return a DuckDB connection, building the database on first run if missing."""
    path = db_path or DEFAULT_DB_PATH
    if not path.exists():
        build_database(path, force_rebuild=False)
    return duckdb.connect(str(path), read_only=read_only)


def query_df(sql: str, params: Optional[list] = None, db_path: Optional[Path] = None) -> pd.DataFrame:
    """Execute a read-only SQL query and return a DataFrame."""
    con = get_connection(read_only=True, db_path=db_path)
    try:
        if params:
            return con.execute(sql, params).df()
        return con.execute(sql).df()
    finally:
        con.close()


if __name__ == "__main__":
    built = build_database(force_rebuild=True)
    print(f"Built DuckDB star schema at {built}")
