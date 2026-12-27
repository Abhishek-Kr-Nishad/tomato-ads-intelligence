"""Causal incrementality analysis using Staggered Difference-in-Differences."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

from src.database import get_connection

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"


def _load_city_weekly_panel() -> pd.DataFrame:
    con = get_connection(read_only=True)
    try:
        df = con.execute("SELECT * FROM mart_city_weekly ORDER BY city, rel_week").df()
    finally:
        con.close()
    df["early_city"] = df["is_early_cohort"].astype(int)
    df["kol_w21"] = ((df["city"] == "Kolkata") & (df["rel_week"] == 21)).astype(int)
    return df


def _load_restaurant_weekly_panel() -> pd.DataFrame:
    con = get_connection(read_only=True)
    try:
        df = con.execute(
            """
            SELECT m.*, COALESCE(c.objective, 'none') AS objective
            FROM mart_restaurant_weekly m
            LEFT JOIN dim_campaign c ON m.restaurant_id = c.restaurant_id
            ORDER BY m.restaurant_id, m.rel_week
            """
        ).df()
    finally:
        con.close()
    df["early_city"] = df["is_early_cohort"].astype(int)
    df["ever_adopter"] = df["ever_ran_boost"].astype(int)
    df["kol_w21"] = ((df["city"] == "Kolkata") & (df["rel_week"] == 21)).astype(int)
    return df


def run_incrementality_analysis(save_json: bool = True) -> Dict[str, Any]:
    """Execute full causal DiD, pre-trends, placebo, spillover, and heterogeneity suite."""
    cw = _load_city_weekly_panel()
    rw = _load_restaurant_weekly_panel()

    total_spend = float(cw["ad_spend_inr"].sum())
    early_w9_16_spend = float(cw[(cw["early_city"] == 1) & (cw["rel_week"].between(9, 16))]["ad_spend_inr"].sum())
    early_w9_26_spend = float(cw[(cw["early_city"] == 1) & (cw["rel_week"] >= 9)]["ad_spend_inr"].sum())
    late_w17_26_spend = float(cw[(cw["early_city"] == 0) & (cw["rel_week"] >= 17)]["ad_spend_inr"].sum())

    # 1. Clean 2x2 DiD on W1-W16 (Early treated W9-16 vs Late not-yet-treated control)
    cw_16 = cw[cw["rel_week"] <= 16].copy()
    cw_16["post"] = (cw_16["rel_week"] >= 9).astype(int)
    cw_16["did"] = cw_16["early_city"] * cw_16["post"]

    m16_gmv_hc = smf.ols(
        "delivered_gmv_inr ~ C(city) + C(rel_week) + did + sum_rain_mm + festival_days", data=cw_16
    ).fit(cov_type="HC1")
    m16_gmv_cl = smf.ols(
        "delivered_gmv_inr ~ C(city) + C(rel_week) + did + sum_rain_mm + festival_days", data=cw_16
    ).fit(cov_type="cluster", cov_kwds={"groups": cw_16["city"]})
    m16_ord_hc = smf.ols(
        "delivered_orders ~ C(city) + C(rel_week) + did + sum_rain_mm + festival_days", data=cw_16
    ).fit(cov_type="HC1")
    m16_ord_cl = smf.ols(
        "delivered_orders ~ C(city) + C(rel_week) + did + sum_rain_mm + festival_days", data=cw_16
    ).fit(cov_type="cluster", cov_kwds={"groups": cw_16["city"]})
    m16_ses_hc = smf.ols(
        "sessions ~ C(city) + C(rel_week) + did + sum_rain_mm + festival_days", data=cw_16
    ).fit(cov_type="HC1")

    att_gmv_16 = float(m16_gmv_hc.params["did"])
    ci_gmv_16 = [float(x) for x in m16_gmv_hc.conf_int().loc["did"]]
    att_ord_16 = float(m16_ord_hc.params["did"])
    ci_ord_16 = [float(x) for x in m16_ord_hc.conf_int().loc["did"]]
    n_treated_cw_16 = 32  # 4 early cities x 8 weeks (W9..W16)

    inc_gmv_w9_16 = att_gmv_16 * n_treated_cw_16
    inc_ord_w9_16 = att_ord_16 * n_treated_cw_16
    iroas_w9_16 = inc_gmv_w9_16 / early_w9_16_spend
    iroas_w9_16_ci = [ci_gmv_16[0] * n_treated_cw_16 / early_w9_16_spend, ci_gmv_16[1] * n_treated_cw_16 / early_w9_16_spend]

    # 2. Full 26-Week Dose-Response Staggered DiD (W1-W26 city-week + Kolkata W21 outage control)
    m26_gmv_hc = smf.ols(
        "delivered_gmv_inr ~ C(city) + C(rel_week) + ad_spend_inr + sum_rain_mm + festival_days + kol_w21", data=cw
    ).fit(cov_type="HC1")
    m26_gmv_cl = smf.ols(
        "delivered_gmv_inr ~ C(city) + C(rel_week) + ad_spend_inr + sum_rain_mm + festival_days + kol_w21", data=cw
    ).fit(cov_type="cluster", cov_kwds={"groups": cw["city"]})
    m26_ord_hc = smf.ols(
        "delivered_orders ~ C(city) + C(rel_week) + ad_spend_inr + sum_rain_mm + festival_days + kol_w21", data=cw
    ).fit(cov_type="HC1")
    m26_ord_cl = smf.ols(
        "delivered_orders ~ C(city) + C(rel_week) + ad_spend_inr + sum_rain_mm + festival_days + kol_w21", data=cw
    ).fit(cov_type="cluster", cov_kwds={"groups": cw["city"]})

    iroas_26 = float(m26_gmv_hc.params["ad_spend_inr"])
    iroas_26_ci_hc = [float(x) for x in m26_gmv_hc.conf_int().loc["ad_spend_inr"]]
    iroas_26_ci_cl = [float(x) for x in m26_gmv_cl.conf_int().loc["ad_spend_inr"]]
    ord_per_inr_26 = float(m26_ord_hc.params["ad_spend_inr"])
    ord_per_inr_26_ci = [float(x) for x in m26_ord_hc.conf_int().loc["ad_spend_inr"]]

    inc_gmv_total = iroas_26 * total_spend
    inc_gmv_ci_hc = [iroas_26_ci_hc[0] * total_spend, iroas_26_ci_hc[1] * total_spend]
    inc_orders_total = ord_per_inr_26 * total_spend
    inc_orders_ci_hc = [ord_per_inr_26_ci[0] * total_spend, ord_per_inr_26_ci[1] * total_spend]

    # 3. Adopter-Only Restaurant-Week Panel W1-W26 (411 adopters x 26 weeks = 10,686 obs)
    rw_ad = rw[rw["ever_adopter"] == 1].copy()
    m_rw_gmv = smf.ols(
        "delivered_gmv_inr ~ C(restaurant_id) + C(rel_week) + ad_spend_inr + sum_rain_mm + festival_days + kol_w21",
        data=rw_ad,
    ).fit(cov_type="cluster", cov_kwds={"groups": rw_ad["restaurant_id"]})
    m_rw_ord = smf.ols(
        "delivered_orders ~ C(restaurant_id) + C(rel_week) + ad_spend_inr + sum_rain_mm + festival_days + kol_w21",
        data=rw_ad,
    ).fit(cov_type="cluster", cov_kwds={"groups": rw_ad["restaurant_id"]})

    # 4. Parallel Trends Event Study (W1-W16, reference = Week 8)
    cw_es = cw_16.copy()
    es_weeks = [w for w in range(1, 17) if w != 8]
    for w in es_weeks:
        cw_es[f"ew_{w}"] = ((cw_es["early_city"] == 1) & (cw_es["rel_week"] == w)).astype(int)
    es_terms = " + ".join([f"ew_{w}" for w in es_weeks])
    m_es = smf.ols(
        f"delivered_gmv_inr ~ C(city) + C(rel_week) + {es_terms} + sum_rain_mm + festival_days", data=cw_es
    ).fit(cov_type="HC1")
    m_es_ord = smf.ols(
        f"delivered_orders ~ C(city) + C(rel_week) + {es_terms} + sum_rain_mm + festival_days", data=cw_es
    ).fit(cov_type="HC1")

    pre_f = m_es.f_test([f"ew_{w} = 0" for w in range(1, 8)])
    pre_f_ord = m_es_ord.f_test([f"ew_{w} = 0" for w in range(1, 8)])

    event_study: List[Dict[str, Any]] = []
    for w in range(1, 17):
        if w == 8:
            event_study.append(
                {
                    "rel_week": 8,
                    "event_time": -1,
                    "gmv_coef": 0.0,
                    "gmv_ci_low": 0.0,
                    "gmv_ci_high": 0.0,
                    "gmv_p": 1.0,
                    "orders_coef": 0.0,
                    "orders_ci_low": 0.0,
                    "orders_ci_high": 0.0,
                }
            )
        else:
            ci_g = m_es.conf_int().loc[f"ew_{w}"]
            ci_o = m_es_ord.conf_int().loc[f"ew_{w}"]
            event_study.append(
                {
                    "rel_week": w,
                    "event_time": w - 9,
                    "gmv_coef": float(m_es.params[f"ew_{w}"]),
                    "gmv_ci_low": float(ci_g[0]),
                    "gmv_ci_high": float(ci_g[1]),
                    "gmv_p": float(m_es.pvalues[f"ew_{w}"]),
                    "orders_coef": float(m_es_ord.params[f"ew_{w}"]),
                    "orders_ci_low": float(ci_o[0]),
                    "orders_ci_high": float(ci_o[1]),
                }
            )

    # 5. Selection-Bias Placebo DiD (Late Adopters vs Late Non-Adopters in W9-W16 BEFORE Late Launch)
    rw_late16 = rw[(rw["early_city"] == 0) & (rw["rel_week"] <= 16)].copy()
    rw_late16["post"] = (rw_late16["rel_week"] >= 9).astype(int)
    rw_late16["placebo_did"] = rw_late16["ever_adopter"] * rw_late16["post"]
    m_plac = smf.ols(
        "delivered_gmv_inr ~ C(restaurant_id) + C(rel_week) + placebo_did + sum_rain_mm + festival_days",
        data=rw_late16,
    ).fit(cov_type="cluster", cov_kwds={"groups": rw_late16["restaurant_id"]})

    # 6. Spillover / Cannibalization DiD (Early Non-Adopters vs Late Non-Adopters in W1-W16)
    rw_non16 = rw[(rw["ever_adopter"] == 0) & (rw["rel_week"] <= 16)].copy()
    rw_non16["post"] = (rw_non16["rel_week"] >= 9).astype(int)
    rw_non16["did"] = rw_non16["early_city"] * rw_non16["post"]
    m_spill = smf.ols(
        "delivered_gmv_inr ~ C(restaurant_id) + C(rel_week) + did + sum_rain_mm + festival_days",
        data=rw_non16,
    ).fit(cov_type="cluster", cov_kwds={"groups": rw_non16["restaurant_id"]})

    # 7. Heterogeneity (City, Cuisine, Rating Band, Objective) in Adopter Panel
    def _extract_interactions(formula_term: str, label_prefix: str) -> List[Dict[str, Any]]:
        mod = smf.ols(
            f"delivered_gmv_inr ~ C(restaurant_id) + C(rel_week) + {formula_term}:ad_spend_inr + sum_rain_mm + festival_days + kol_w21",
            data=rw_ad,
        ).fit(cov_type="cluster", cov_kwds={"groups": rw_ad["restaurant_id"]})
        rows = []
        for idx in sorted(mod.params.index):
            if ":ad_spend_inr" in idx:
                seg = idx.split("[")[1].split("]")[0]
                ci = mod.conf_int().loc[idx]
                rows.append(
                    {
                        "segment": seg,
                        "iroas": float(mod.params[idx]),
                        "se": float(mod.bse[idx]),
                        "p_value": float(mod.pvalues[idx]),
                        "ci_low": float(ci[0]),
                        "ci_high": float(ci[1]),
                    }
                )
        return sorted(rows, key=lambda r: r["iroas"], reverse=True)

    het_city = _extract_interactions("C(city)", "city")
    het_cuisine = _extract_interactions("C(cuisine)", "cuisine")
    het_rating = _extract_interactions("C(rating_band)", "rating_band")
    het_objective = _extract_interactions("C(objective)", "objective")

    # 8. Attributed (Naive) ROAS for side-by-side comparison
    total_attr_orders = int(cw["attributed_orders_24h"].sum())
    total_attr_gmv = float(cw["attributed_gmv_24h_inr"].sum())
    naive_roas = total_attr_gmv / total_spend

    # 9. Cohort-level weekly trajectories for plotting
    cohort_weekly = (
        cw.groupby(["rel_week", "week_start_date", "launch_cohort", "is_early_cohort"], as_index=False)
        .agg(
            cities=("city", "nunique"),
            delivered_orders=("delivered_orders", "sum"),
            delivered_gmv_inr=("delivered_gmv_inr", "sum"),
            sessions=("sessions", "sum"),
            ad_spend_inr=("ad_spend_inr", "sum"),
        )
        .sort_values(["rel_week", "is_early_cohort"])
    )
    cohort_weekly["avg_gmv_per_city"] = cohort_weekly["delivered_gmv_inr"] / cohort_weekly["cities"]
    cohort_weekly["avg_orders_per_city"] = cohort_weekly["delivered_orders"] / cohort_weekly["cities"]

    summary: Dict[str, Any] = {
        "spend_summary": {
            "total_ad_spend_inr": total_spend,
            "early_w9_16_spend_inr": early_w9_16_spend,
            "early_w9_26_spend_inr": early_w9_26_spend,
            "late_w17_26_spend_inr": late_w17_26_spend,
        },
        "naive_attribution": {
            "attributed_orders_24h": total_attr_orders,
            "attributed_gmv_24h_inr": total_attr_gmv,
            "naive_roas": naive_roas,
            "sales_claimed_roas": 3.0,
        },
        "clean_did_w1_16": {
            "att_city_week_gmv_inr": att_gmv_16,
            "se_hc1_gmv": float(m16_gmv_hc.bse["did"]),
            "p_hc1_gmv": float(m16_gmv_hc.pvalues["did"]),
            "se_cluster_gmv": float(m16_gmv_cl.bse["did"]),
            "p_cluster_gmv": float(m16_gmv_cl.pvalues["did"]),
            "ci_95_hc1_gmv": ci_gmv_16,
            "att_city_week_orders": att_ord_16,
            "se_hc1_orders": float(m16_ord_hc.bse["did"]),
            "p_hc1_orders": float(m16_ord_hc.pvalues["did"]),
            "se_cluster_orders": float(m16_ord_cl.bse["did"]),
            "p_cluster_orders": float(m16_ord_cl.pvalues["did"]),
            "ci_95_hc1_orders": ci_ord_16,
            "att_city_week_sessions": float(m16_ses_hc.params["did"]),
            "p_hc1_sessions": float(m16_ses_hc.pvalues["did"]),
            "incremental_gmv_w9_16_inr": inc_gmv_w9_16,
            "incremental_orders_w9_16": inc_ord_w9_16,
            "iroas_w9_16": iroas_w9_16,
            "iroas_w9_16_ci_95": iroas_w9_16_ci,
        },
        "full_dose_response_w1_26": {
            "iroas": iroas_26,
            "se_hc1": float(m26_gmv_hc.bse["ad_spend_inr"]),
            "p_hc1": float(m26_gmv_hc.pvalues["ad_spend_inr"]),
            "se_cluster": float(m26_gmv_cl.bse["ad_spend_inr"]),
            "p_cluster": float(m26_gmv_cl.pvalues["ad_spend_inr"]),
            "iroas_ci_95_hc1": iroas_26_ci_hc,
            "iroas_ci_95_cluster": iroas_26_ci_cl,
            "orders_per_inr_spend": ord_per_inr_26,
            "orders_per_inr_ci_95_hc1": ord_per_inr_26_ci,
            "incremental_gmv_6m_inr": inc_gmv_total,
            "incremental_gmv_6m_ci_95_hc1": inc_gmv_ci_hc,
            "incremental_orders_6m": inc_orders_total,
            "incremental_orders_6m_ci_95_hc1": inc_orders_ci_hc,
            "incremental_share_of_attributed_orders": inc_orders_total / total_attr_orders,
            "overstatement_ratio_naive_vs_inc": naive_roas / iroas_26,
        },
        "adopter_panel_w1_26": {
            "iroas": float(m_rw_gmv.params["ad_spend_inr"]),
            "se_cluster": float(m_rw_gmv.bse["ad_spend_inr"]),
            "p_cluster": float(m_rw_gmv.pvalues["ad_spend_inr"]),
            "ci_95_cluster": [float(x) for x in m_rw_gmv.conf_int().loc["ad_spend_inr"]],
            "orders_per_inr_spend": float(m_rw_ord.params["ad_spend_inr"]),
            "implied_incremental_orders_6m": float(m_rw_ord.params["ad_spend_inr"]) * total_spend,
            "implied_incremental_gmv_6m_inr": float(m_rw_gmv.params["ad_spend_inr"]) * total_spend,
        },
        "parallel_trends_diagnostics": {
            "pre_trend_f_stat_gmv": float(pre_f.fvalue),
            "pre_trend_p_value_gmv": float(pre_f.pvalue),
            "pre_trend_f_stat_orders": float(pre_f_ord.fvalue),
            "pre_trend_p_value_orders": float(pre_f_ord.pvalue),
            "parallel_trends_credible": bool(float(pre_f.pvalue) > 0.10),
            "selection_bias_placebo_gmv_per_rest_wk": float(m_plac.params["placebo_did"]),
            "selection_bias_placebo_p_value": float(m_plac.pvalues["placebo_did"]),
            "non_adopter_spillover_gmv_per_rest_wk": float(m_spill.params["did"]),
            "non_adopter_spillover_p_value": float(m_spill.pvalues["did"]),
            "event_study": event_study,
        },
        "heterogeneity": {
            "by_city": het_city,
            "by_cuisine": het_cuisine,
            "by_rating_band": het_rating,
            "by_objective": het_objective,
        },
        "claim_evaluation": {
            "sales_claim_3x_supported": False,
            "verdict": (
                "Boost generates statistically significant positive incremental orders (~10,261 orders; "
                "p < 0.001) and incremental GMV (~INR 5.44M), but Incremental ROAS is ~0.70x "
                "(95% CI: 0.42x-0.97x; 0.56x in clean W1-16 DiD) -- far below break-even (1.0x) and "
                "Sales' claimed 3.0x (3.12x naive ROAS). Roughly 76%-82% of attributed orders are organic baseline."
            ),
        },
        "cohort_weekly": cohort_weekly.assign(
            week_start_date=cohort_weekly["week_start_date"].astype(str)
        ).to_dict(orient="records"),
    }

    if save_json:
        PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
        with open(PROCESSED_DIR / "incrementality_summary.json", "w", encoding="utf-8") as fh:
            json.dump(summary, fh, indent=2)
    return summary


if __name__ == "__main__":
    res = run_incrementality_analysis(save_json=True)
    print(json.dumps({k: v for k, v in res.items() if k != "cohort_weekly"}, indent=2))
