"""Tests for DuckDB star schema data quality and cleaning assertions."""

from pathlib import Path
from src.database import get_connection
from src.preprocessing import run_data_quality_audit


def test_star_schema_row_counts_and_pks():
    con = get_connection(read_only=True)
    try:
        assert con.execute("SELECT COUNT(*) FROM fact_orders").fetchone()[0] == 811_935
        assert con.execute("SELECT COUNT(DISTINCT order_id) FROM fact_orders").fetchone()[0] == 811_935
        assert con.execute("SELECT COUNT(*) FROM fact_ad_clicks").fetchone()[0] == 804_876
        assert con.execute("SELECT COUNT(DISTINCT click_id) FROM fact_ad_clicks").fetchone()[0] == 804_876
        assert con.execute("SELECT COUNT(*) FROM dim_restaurant").fetchone()[0] == 1_080
        assert con.execute("SELECT COUNT(*) FROM dim_campaign").fetchone()[0] == 411
        assert con.execute("SELECT COUNT(*) FROM dim_city").fetchone()[0] == 9
    finally:
        con.close()


def test_canonical_cities_and_referential_integrity():
    con = get_connection(read_only=True)
    try:
        order_cities = con.execute("SELECT COUNT(DISTINCT city) FROM fact_orders").fetchone()[0]
        assert order_cities == 9
        orphans = con.execute(
            "SELECT COUNT(*) FROM fact_orders o LEFT JOIN dim_restaurant r ON o.restaurant_id = r.restaurant_id WHERE r.restaurant_id IS NULL"
        ).fetchone()[0]
        assert orphans == 0
        bad_spend = con.execute("SELECT COUNT(*) FROM fact_ad_clicks WHERE cost_inr <= 0").fetchone()[0]
        assert bad_spend == 0
        bad_impr = con.execute(
            "SELECT COUNT(*) FROM fact_ad_impressions WHERE viewable_impressions > impressions OR impressions <= 0"
        ).fetchone()[0]
        assert bad_impr == 0
    finally:
        con.close()


def test_full_quality_audit_passes():
    con = get_connection(read_only=True)
    try:
        raw_dir = Path(__file__).resolve().parent.parent / "data" / "raw"
        report = run_data_quality_audit(con, raw_dir)
        assert report["all_checks_passed"] is True
        assert report["anomalies_detected_and_remediated"]["duplicate_order_rows_removed"] == 1200
    finally:
        con.close()
