"""Tests for causal incrementality DiD estimates and Week 21 root-cause analysis."""

import pytest
from src.incrementality import run_incrementality_analysis
from src.root_cause import run_week21_investigation


def test_causal_incrementality_and_parallel_trends():
    res = run_incrementality_analysis(save_json=False)
    pt = res["parallel_trends_diagnostics"]
    assert pt["parallel_trends_credible"] is True
    assert pt["pre_trend_p_value_gmv"] > 0.10
    assert pt["selection_bias_placebo_p_value"] < 0.001

    c16 = res["clean_did_w1_16"]
    assert 0.1 < c16["iroas_w9_16"] < 1.0
    assert c16["p_hc1_gmv"] < 0.05

    dr = res["full_dose_response_w1_26"]
    assert 0.4 < dr["iroas"] < 1.0
    assert dr["iroas_ci_95_hc1"][0] < dr["iroas"] < dr["iroas_ci_95_hc1"][1]
    assert dr["iroas_ci_95_hc1"][1] < 3.0
    assert res["claim_evaluation"]["sales_claim_3x_supported"] is False


def test_week21_kolkata_root_cause():
    w21 = run_week21_investigation(save_json=False)
    ka = w21["kolkata_anomaly"]
    rc = w21["planted_root_cause"]
    assert ka["w20_delivered_gmv_inr"] == pytest.approx(1_895_020.0, rel=1e-6)
    assert ka["w21_delivered_gmv_inr"] == pytest.approx(1_498_844.0, rel=1e-6)
    assert ka["absolute_gmv_decline_inr"] == pytest.approx(396_176.0, rel=1e-6)
    assert rc["v740_upi_failed"] == 606
    assert rc["v740_upi_attempts"] == 940
    assert rc["v740_upi_fail_pct"] == pytest.approx(64.47, abs=0.05)
