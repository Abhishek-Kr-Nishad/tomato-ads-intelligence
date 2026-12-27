"""Tests for semantic metric definitions, KPI consistency, and business questions."""

import pytest
from src.business_questions import run_all_business_questions
from src.metrics import (
    get_campaign_performance,
    get_city_performance,
    get_executive_kpis,
    get_weekly_trends,
    load_semantic_layer,
)


def test_semantic_layer_contains_required_metrics():
    yml = load_semantic_layer()
    required = {
        "gmv",
        "roas",
        "incremental_roas",
        "ctr",
        "conversion_rate",
        "ad_spend",
        "incremental_orders",
        "average_order_value",
        "cpc",
        "cost_per_order",
    }
    assert required.issubset(set(yml["metrics"].keys()))


def test_executive_kpis_reconcile_exactly():
    kpis = get_executive_kpis()
    assert kpis["delivered_orders"] == 766_975
    assert kpis["total_order_attempts"] == 811_935
    assert kpis["delivered_gmv_inr"] == pytest.approx(440_228_493.0, rel=1e-6)
    assert kpis["ad_spend_inr"] == pytest.approx(7_774_394.02, rel=1e-6)
    assert kpis["clicks"] == 804_876
    assert kpis["impressions"] == 35_090_638
    assert kpis["attributed_orders_24h"] == 42_176
    assert kpis["attributed_roas"] == pytest.approx(3.124256, rel=1e-4)
    assert kpis["ctr"] == pytest.approx(804_876 / 35_090_638, rel=1e-6)
    assert kpis["conversion_rate"] == pytest.approx(42_176 / 804_876, rel=1e-6)


def test_filtered_queries_and_business_questions():
    kol_kpis = get_executive_kpis(cities=["Kolkata"])
    all_kpis = get_executive_kpis()
    assert kol_kpis["delivered_gmv_inr"] < all_kpis["delivered_gmv_inr"]

    city_df = get_city_performance()
    assert len(city_df) == 9
    assert city_df.sort_values("ctr", ascending=False).iloc[0]["city"] == "Ahmedabad"

    camp_df = get_campaign_performance()
    assert len(camp_df) == 411

    wk_df = get_weekly_trends()
    assert len(wk_df) == 26

    bq = run_all_business_questions(save_csv=False)
    assert len(bq) == 15
    assert "440228493" in bq.loc[bq["question_id"] == "Q01", "actual_result"].iloc[0]
    assert "RCHE093" in bq.loc[bq["question_id"] == "Q12", "actual_result"].iloc[0]
