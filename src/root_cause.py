"""Week 21 GMV anomaly root-cause investigation and decomposition."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

import numpy as np
import pandas as pd

from src.database import get_connection

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"


def run_week21_investigation(save_json: bool = True) -> Dict[str, Any]:
    """Quantify Week 21 city anomalies, funnel decomposition, and Android v7.4.0 UPI outage."""
    con = get_connection(read_only=True)
    try:
        # 1. City-level W20 vs W21 comparison (Delivered GMV = Traffic * AttemptRate * CompletionRate * AOV)
        city_cmp = con.execute(
            """
            WITH ord AS (
                SELECT
                    city,
                    rel_week,
                    COUNT(*) AS attempts,
                    COUNT(*) FILTER (WHERE is_delivered) AS delivered_orders,
                    COUNT(*) FILTER (WHERE status = 'cancelled') AS cancelled_orders,
                    COUNT(*) FILTER (WHERE status = 'payment_failed') AS payment_failed_orders,
                    SUM(items_value_inr) FILTER (WHERE is_delivered) AS delivered_gmv,
                    SUM(items_value_inr) AS all_attempts_gmv,
                    AVG(items_value_inr) FILTER (WHERE is_delivered) AS delivered_aov
                FROM fact_orders
                WHERE rel_week IN (20, 21, 22)
                GROUP BY 1, 2
            ),
            ses AS (
                SELECT city, rel_week, SUM(sessions) AS sessions
                FROM fact_sessions
                WHERE rel_week IN (20, 21, 22)
                GROUP BY 1, 2
            ),
            cal AS (
                SELECT city, rel_week,
                       SUM(rain_mm) AS rain_mm,
                       MAX(CAST(is_festival AS INTEGER)) AS has_festival,
                       STRING_AGG(DISTINCT festival_name, ', ') AS festivals
                FROM dim_calendar
                WHERE rel_week IN (20, 21, 22)
                GROUP BY 1, 2
            )
            SELECT
                o.city, o.rel_week, s.sessions, o.attempts, o.delivered_orders,
                o.cancelled_orders, o.payment_failed_orders,
                o.delivered_gmv, o.all_attempts_gmv, o.delivered_aov,
                c.rain_mm, c.has_festival, c.festivals
            FROM ord o
            JOIN ses s ON o.city = s.city AND o.rel_week = s.rel_week
            JOIN cal c ON o.city = c.city AND o.rel_week = c.rel_week
            ORDER BY o.city, o.rel_week
            """
        ).df()

        # 2. Kolkata weekly history (W1-W26)
        kol_weekly = con.execute(
            """
            SELECT
                rel_week,
                week_start_date,
                sessions,
                total_orders AS attempts,
                delivered_orders,
                cancelled_orders,
                payment_failed_orders,
                delivered_gmv_inr,
                all_orders_gmv_inr,
                sum_rain_mm
            FROM mart_city_weekly
            WHERE city = 'Kolkata'
            ORDER BY rel_week
            """
        ).df()

        # 3. Kolkata Week 21 daily breakdown + app version breakdown
        kol_daily = con.execute(
            """
            WITH o AS (
                SELECT
                    order_date,
                    rel_week,
                    COUNT(*) AS attempts,
                    COUNT(*) FILTER (WHERE is_delivered) AS delivered_orders,
                    COUNT(*) FILTER (WHERE status = 'cancelled') AS cancelled_orders,
                    COUNT(*) FILTER (WHERE status = 'payment_failed') AS payment_failed_orders,
                    SUM(items_value_inr) FILTER (WHERE is_delivered) AS delivered_gmv,
                    SUM(items_value_inr) FILTER (WHERE status = 'payment_failed') AS failed_gmv
                FROM fact_orders
                WHERE city = 'Kolkata' AND rel_week IN (20, 21, 22)
                GROUP BY 1, 2
            ),
            s AS (
                SELECT date_id, SUM(sessions) AS sessions
                FROM fact_sessions
                WHERE city = 'Kolkata' AND rel_week IN (20, 21, 22)
                GROUP BY 1
            ),
            c AS (
                SELECT date_id, rain_mm, is_festival, festival_name
                FROM dim_calendar
                WHERE city = 'Kolkata' AND rel_week IN (20, 21, 22)
            )
            SELECT o.order_date, o.rel_week, s.sessions, o.attempts, o.delivered_orders,
                   o.cancelled_orders, o.payment_failed_orders, o.delivered_gmv,
                   COALESCE(o.failed_gmv, 0.0) AS failed_gmv, c.rain_mm, c.is_festival
            FROM o
            JOIN s ON o.order_date = s.date_id
            JOIN c ON o.order_date = c.date_id
            ORDER BY o.order_date
            """
        ).df()

        # 4. App version x payment method failure rates in Kolkata W21 (and all cities W21)
        kol_version_pm = con.execute(
            """
            SELECT
                platform,
                app_version,
                payment_method,
                COUNT(*) AS attempts,
                COUNT(*) FILTER (WHERE is_delivered) AS delivered,
                COUNT(*) FILTER (WHERE status = 'cancelled') AS cancelled,
                COUNT(*) FILTER (WHERE status = 'payment_failed') AS payment_failed,
                ROUND(COUNT(*) FILTER (WHERE status = 'payment_failed') * 100.0 / COUNT(*), 2) AS payment_fail_pct,
                COALESCE(SUM(items_value_inr) FILTER (WHERE status = 'payment_failed'), 0.0) AS failed_gmv_inr
            FROM fact_orders
            WHERE city = 'Kolkata' AND rel_week = 21
            GROUP BY 1, 2, 3
            ORDER BY payment_failed DESC, attempts DESC
            """
        ).df()

        # 5. Android app version summary in Kolkata W21
        kol_android_ver = con.execute(
            """
            SELECT
                app_version,
                COUNT(*) AS attempts,
                COUNT(*) FILTER (WHERE is_delivered) AS delivered,
                COUNT(*) FILTER (WHERE status = 'payment_failed') AS payment_failed,
                ROUND(COUNT(*) FILTER (WHERE status = 'payment_failed') * 100.0 / COUNT(*), 2) AS payment_fail_pct,
                COALESCE(SUM(items_value_inr) FILTER (WHERE status = 'payment_failed'), 0.0) AS failed_gmv_inr,
                COUNT(*) FILTER (WHERE payment_method = 'UPI') AS upi_attempts,
                COUNT(*) FILTER (WHERE payment_method = 'UPI' AND status = 'payment_failed') AS upi_failed,
                ROUND(
                    COUNT(*) FILTER (WHERE payment_method = 'UPI' AND status = 'payment_failed') * 100.0
                    / NULLIF(COUNT(*) FILTER (WHERE payment_method = 'UPI'), 0), 2
                ) AS upi_fail_pct
            FROM fact_orders
            WHERE city = 'Kolkata' AND rel_week = 21 AND platform = 'android'
            GROUP BY 1
            ORDER BY 1
            """
        ).df()
    finally:
        con.close()

    # Build City W20 vs W21 bridge
    w20 = city_cmp[city_cmp["rel_week"] == 20].set_index("city")
    w21 = city_cmp[city_cmp["rel_week"] == 21].set_index("city")

    city_bridge = pd.DataFrame(
        {
            "city": w20.index,
            "w20_delivered_gmv": w20["delivered_gmv"].values,
            "w21_delivered_gmv": w21["delivered_gmv"].values,
            "gmv_diff_inr": (w21["delivered_gmv"] - w20["delivered_gmv"]).values,
            "gmv_pct_change": ((w21["delivered_gmv"] - w20["delivered_gmv"]) / w20["delivered_gmv"]).values,
            "w20_payment_failed": w20["payment_failed_orders"].values,
            "w21_payment_failed": w21["payment_failed_orders"].values,
            "w21_has_festival": w21["has_festival"].values,
            "w21_festivals": w21["festivals"].fillna("").values,
            "w21_rain_mm": w21["rain_mm"].values,
        }
    ).sort_values("gmv_diff_inr")

    # All-India totals W20 vs W21
    all_w20_gmv = float(w20["delivered_gmv"].sum())
    all_w21_gmv = float(w21["delivered_gmv"].sum())
    all_w20_attempts_gmv = float(w20["all_attempts_gmv"].sum())
    all_w21_attempts_gmv = float(w21["all_attempts_gmv"].sum())

    # Kolkata specific decomposition: GMV = Sessions * (Attempts/Session) * (Delivered/Attempts) * AOV
    k20 = w20.loc["Kolkata"]
    k21 = w21.loc["Kolkata"]

    s20, s21 = float(k20["sessions"]), float(k21["sessions"])
    a20, a21 = float(k20["attempts"]), float(k21["attempts"])
    d20, d21 = float(k20["delivered_orders"]), float(k21["delivered_orders"])
    g20, g21 = float(k20["delivered_gmv"]), float(k21["delivered_gmv"])

    ar20, ar21 = a20 / s20, a21 / s21
    cr20, cr21 = d20 / a20, d21 / a21
    aov20, aov21 = g20 / d20, g21 / d21

    # Logarithmic Mean Divisia Index (LMDI) exact additive decomposition of Kolkata GMV drop
    delta_gmv = g21 - g20
    L = (g21 - g20) / (np.log(g21) - np.log(g20))
    traffic_effect = float(L * np.log(s21 / s20))
    attempt_rate_effect = float(L * np.log(ar21 / ar20))
    completion_rate_effect = float(L * np.log(cr21 / cr20))
    aov_effect = float(L * np.log(aov21 / aov20))

    # Quantify Android v7.4.0 UPI bug impact directly
    v740 = kol_android_ver[kol_android_ver["app_version"] == "7.4.0"].iloc[0]
    baseline_upi_fail_rate = 0.015  # ~1.24% on 7.3.5 / 1.92% on 7.4.1
    excess_upi_failures = int(round(int(v740["upi_attempts"]) * (float(v740["upi_fail_pct"]) / 100.0 - baseline_upi_fail_rate)))

    summary: Dict[str, Any] = {
        "all_india_w20_vs_w21": {
            "w20_delivered_gmv_inr": all_w20_gmv,
            "w21_delivered_gmv_inr": all_w21_gmv,
            "delivered_gmv_change_inr": all_w21_gmv - all_w20_gmv,
            "delivered_gmv_change_pct": (all_w21_gmv - all_w20_gmv) / all_w20_gmv,
            "w20_all_attempts_gmv_inr": all_w20_attempts_gmv,
            "w21_all_attempts_gmv_inr": all_w21_attempts_gmv,
            "all_attempts_gmv_change_inr": all_w21_attempts_gmv - all_w20_attempts_gmv,
            "all_attempts_gmv_change_pct": (all_w21_attempts_gmv - all_w20_attempts_gmv) / all_w20_attempts_gmv,
            "masking_explanation": (
                "All-India delivered GMV rose slightly (+INR 114,736 / +0.67%) in Week 21 because Raksha Bandhan "
                "(2026-08-28) boosted 5 cities (Ahmedabad, Delhi, Jaipur, Mumbai, Pune), masking an isolated -20.91% "
                "(-INR 396,176) crash in Kolkata."
            ),
        },
        "kolkata_anomaly": {
            "w20_delivered_gmv_inr": g20,
            "w21_delivered_gmv_inr": g21,
            "absolute_gmv_decline_inr": g20 - g21,
            "pct_gmv_decline": (g21 - g20) / g20,
            "w20_sessions": int(s20),
            "w21_sessions": int(s21),
            "sessions_pct_change": (s21 - s20) / s20,
            "w20_attempts": int(a20),
            "w21_attempts": int(a21),
            "w20_delivered_orders": int(d20),
            "w21_delivered_orders": int(d21),
            "w20_payment_failed_orders": int(k20["payment_failed_orders"]),
            "w21_payment_failed_orders": int(k21["payment_failed_orders"]),
            "w20_completion_rate": cr20,
            "w21_completion_rate": cr21,
            "w20_aov_inr": aov20,
            "w21_aov_inr": aov21,
        },
        "lmdi_decomposition_kolkata": {
            "total_gmv_change_inr": float(delta_gmv),
            "traffic_sessions_effect_inr": traffic_effect,
            "attempt_rate_effect_inr": attempt_rate_effect,
            "completion_rate_effect_inr": completion_rate_effect,
            "aov_effect_inr": aov_effect,
            "completion_share_of_drop_pct": abs(completion_rate_effect) / abs(delta_gmv) * 100.0,
        },
        "planted_root_cause": {
            "cause": "Android app version 7.4.0 UPI payment failure regression deployed exclusively in Kolkata (Aug 24-29, 2026)",
            "v740_total_attempts": int(v740["attempts"]),
            "v740_payment_failed": int(v740["payment_failed"]),
            "v740_failed_gmv_inr": float(v740["failed_gmv_inr"]),
            "v740_upi_attempts": int(v740["upi_attempts"]),
            "v740_upi_failed": int(v740["upi_failed"]),
            "v740_upi_fail_pct": float(v740["upi_fail_pct"]),
            "estimated_excess_upi_failures": excess_upi_failures,
            "hotfix_version": "7.4.1 (rolled out 2026-08-30; UPI failure rate restored to 1.92%)",
            "v740_share_of_kolkata_w21_payment_failures_pct": int(v740["payment_failed"]) / int(k21["payment_failed_orders"]) * 100.0,
        },
        "city_bridge": city_bridge.to_dict(orient="records"),
        "kolkata_weekly": kol_weekly.assign(week_start_date=kol_weekly["week_start_date"].astype(str)).to_dict(orient="records"),
        "kolkata_daily": kol_daily.assign(order_date=kol_daily["order_date"].astype(str)).to_dict(orient="records"),
        "kolkata_android_versions": kol_android_ver.to_dict(orient="records"),
        "kolkata_version_payment_matrix": kol_version_pm.to_dict(orient="records"),
    }

    if save_json:
        PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
        with open(PROCESSED_DIR / "week21_summary.json", "w", encoding="utf-8") as fh:
            json.dump(summary, fh, indent=2)
    return summary


if __name__ == "__main__":
    out = run_week21_investigation(save_json=True)
    print(
        json.dumps(
            {
                "all_india": out["all_india_w20_vs_w21"],
                "kolkata": out["kolkata_anomaly"],
                "lmdi": out["lmdi_decomposition_kolkata"],
                "root_cause": out["planted_root_cause"],
            },
            indent=2,
        )
    )
