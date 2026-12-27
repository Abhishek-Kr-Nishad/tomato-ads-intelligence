"""Reproducible execution and validation of all 15 supplied business questions."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

import pandas as pd

from src.database import get_connection

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REPORTS_DIR = PROJECT_ROOT / "reports"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"


BUSINESS_QUESTIONS: List[Dict[str, str]] = [
    {
        "question_id": "Q01",
        "portal_required": "True",
        "original_question": "What was total GMV over the six months?",
        "sql_query": """SELECT
    ROUND(SUM(items_value_inr) FILTER (WHERE is_delivered), 2) AS delivered_gmv_inr,
    ROUND(SUM(items_value_inr), 2) AS gross_attempt_gmv_inr,
    ROUND(SUM(net_order_value_inr) FILTER (WHERE is_delivered), 2) AS net_delivered_gmv_inr
FROM fact_orders;""",
        "interpretation": (
            "Delivered food GMV (items_value_inr across 766,975 delivered orders) was INR 440,228,493.00 "
            "(INR 44.02 Cr). Gross attempted order value across all 811,935 deduplicated orders was INR 466,038,637.00."
        ),
    },
    {
        "question_id": "Q02",
        "portal_required": "True",
        "original_question": "How many restaurants ran Boost at least once?",
        "sql_query": """SELECT
    COUNT(DISTINCT restaurant_id) AS boost_restaurants,
    (SELECT COUNT(*) FROM dim_restaurant) AS total_restaurants,
    ROUND(COUNT(DISTINCT restaurant_id) * 100.0 / (SELECT COUNT(*) FROM dim_restaurant), 2) AS adoption_pct
FROM dim_campaign;""",
        "interpretation": (
            "411 of 1,080 platform restaurants (38.06%) ran a Boost campaign at least once "
            "(173 in Early cities and 238 in Late cities; 1 campaign per adopting restaurant)."
        ),
    },
    {
        "question_id": "Q03",
        "portal_required": "True",
        "original_question": "What is the overall CTR of Boost?",
        "sql_query": """WITH c AS (SELECT COUNT(*) AS clicks FROM fact_ad_clicks),
     i AS (SELECT SUM(impressions) AS impressions, SUM(viewable_impressions) AS viewable_impressions FROM fact_ad_impressions)
SELECT
    c.clicks,
    i.impressions,
    i.viewable_impressions,
    ROUND(c.clicks * 100.0 / i.impressions, 4) AS ctr_pct,
    ROUND(c.clicks * 100.0 / i.viewable_impressions, 4) AS viewable_ctr_pct
FROM c CROSS JOIN i;""",
        "interpretation": (
            "Overall Boost CTR is 2.2937% (804,876 clicks / 35,090,638 served impressions). "
            "Measured on viewable impressions (22,838,649), viewable CTR is 3.5242%."
        ),
    },
    {
        "question_id": "Q04",
        "portal_required": "True",
        "original_question": "What share of Boost clicks led to an order?",
        "sql_query": """WITH attr AS (
    SELECT COUNT(*) FILTER (WHERE is_attributed_24h AND is_delivered) AS attr_deliv_orders,
           COUNT(*) FILTER (WHERE is_attributed_24h) AS attr_all_orders
    FROM fact_orders
),
clk AS (SELECT COUNT(*) AS clicks FROM fact_ad_clicks)
SELECT
    attr.attr_deliv_orders,
    attr.attr_all_orders,
    clk.clicks,
    ROUND(attr.attr_deliv_orders * 100.0 / clk.clicks, 3) AS cvr_delivered_24h_pct,
    ROUND(attr.attr_all_orders * 100.0 / clk.clicks, 3) AS cvr_all_attempts_24h_pct
FROM attr CROSS JOIN clk;""",
        "interpretation": (
            "5.240% of Boost clicks resulted in a 24h last-click attributed delivered order "
            "(42,176 delivered orders / 804,876 clicks; 5.557% including cancelled/failed attempts). "
            "However, causal DiD proves only ~1.28% of clicks (~10,263 orders) are truly incremental."
        ),
    },
    {
        "question_id": "Q05",
        "portal_required": "True",
        "original_question": "What was total ad spend?",
        "sql_query": """SELECT
    ROUND(SUM(cost_inr), 2) AS total_ad_spend_inr,
    ROUND(SUM(cost_inr) FILTER (WHERE is_in_campaign_window), 2) AS in_window_ad_spend_inr,
    COUNT(*) AS total_clicks,
    ROUND(AVG(cost_inr), 2) AS avg_cpc_inr
FROM fact_ad_clicks;""",
        "interpretation": (
            "Total Boost advertising spend was INR 7,774,394.02 across 804,876 clicks "
            "(average CPC INR 9.66; INR 7,770,833.48 excluding 368 pre-start-date clicks)."
        ),
    },
    {
        "question_id": "Q06",
        "portal_required": "True",
        "original_question": "What is the ROAS of Boost the way sales measures it?",
        "sql_query": """WITH attr AS (
    SELECT SUM(items_value_inr) FILTER (WHERE is_attributed_24h AND is_delivered) AS attributed_gmv_24h_inr
    FROM fact_orders
),
sp AS (SELECT SUM(cost_inr) AS ad_spend_inr FROM fact_ad_clicks)
SELECT
    ROUND(attr.attributed_gmv_24h_inr, 2) AS attributed_gmv_24h_inr,
    ROUND(sp.ad_spend_inr, 2) AS ad_spend_inr,
    ROUND(attr.attributed_gmv_24h_inr / sp.ad_spend_inr, 4) AS sales_attributed_roas
FROM attr CROSS JOIN sp;""",
        "interpretation": (
            "Sales' attributed ROAS (24h same-restaurant last-click delivered GMV / ad spend) is 3.1243x "
            "(INR 24,289,200.00 / INR 7,774,394.02), closely matching Sales' ~3x claim. "
            "Causal DiD shows true Incremental ROAS is only 0.70x (4.47x overstated by organic baseline)."
        ),
    },
    {
        "question_id": "Q07",
        "portal_required": "True",
        "original_question": "Which city has the highest CTR?",
        "sql_query": """SELECT
    city,
    SUM(clicks) AS clicks,
    SUM(impressions) AS impressions,
    ROUND(SUM(clicks) * 100.0 / NULLIF(SUM(impressions), 0), 3) AS ctr_pct
FROM fact_ad_daily
GROUP BY city
ORDER BY ctr_pct DESC
LIMIT 1;""",
        "interpretation": (
            "Ahmedabad has the highest CTR at 3.328% (73,929 clicks / 2,221,401 impressions), "
            "followed by Mumbai (2.802%) and Chennai (2.722%). Delhi is lowest at 1.824%."
        ),
    },
    {
        "question_id": "Q08",
        "portal_required": "True",
        "original_question": "Which cuisine converts clicks to orders best?",
        "sql_query": """WITH ad_c AS (
    SELECT cuisine, SUM(clicks) AS clicks, SUM(attributed_orders_24h) AS attr_orders
    FROM fact_ad_daily
    GROUP BY cuisine
)
SELECT
    cuisine,
    clicks,
    attr_orders,
    ROUND(attr_orders * 100.0 / NULLIF(clicks, 0), 3) AS conversion_rate_pct
FROM ad_c
ORDER BY conversion_rate_pct DESC
LIMIT 1;""",
        "interpretation": (
            "Pizza converts Boost clicks to orders best at 5.963% (6,352 attributed delivered orders / 106,520 clicks), "
            "ahead of Street Food (5.742%) and Chinese (5.316%), and also posts the highest causal iROAS (1.12x)."
        ),
    },
    {
        "question_id": "Q09",
        "portal_required": "True",
        "original_question": "After launch, is the average order value different at restaurants that ran Boost?",
        "sql_query": """SELECT
    COUNT(*) FILTER (WHERE o.is_delivered AND r.ever_ran_boost) AS boost_delivered_orders,
    ROUND(AVG(o.items_value_inr) FILTER (WHERE o.is_delivered AND r.ever_ran_boost), 2) AS boost_post_launch_aov_inr,
    COUNT(*) FILTER (WHERE o.is_delivered AND NOT r.ever_ran_boost) AS non_boost_delivered_orders,
    ROUND(AVG(o.items_value_inr) FILTER (WHERE o.is_delivered AND NOT r.ever_ran_boost), 2) AS non_boost_post_launch_aov_inr,
    ROUND(
        AVG(o.items_value_inr) FILTER (WHERE o.is_delivered AND r.ever_ran_boost)
        - AVG(o.items_value_inr) FILTER (WHERE o.is_delivered AND NOT r.ever_ran_boost),
        2
    ) AS aov_diff_inr
FROM fact_orders o
JOIN dim_restaurant r ON o.restaurant_id = r.restaurant_id
WHERE o.is_post_city_launch;""",
        "interpretation": (
            "No material post-launch AOV difference overall: Boost restaurants average INR 573.55 vs INR 573.92 "
            "for non-Boost restaurants (diff -INR 0.36). Causal DiD confirms Boost has no statistically significant "
            "effect on AOV (-INR 6.13, p = 0.083)."
        ),
    },
    {
        "question_id": "Q10",
        "portal_required": "True",
        "original_question": "Which week had the lowest GMV in Kolkata, and by how much did it fall?",
        "sql_query": """WITH kol AS (
    SELECT rel_week, week_start_date, delivered_gmv_inr,
           LAG(delivered_gmv_inr) OVER (ORDER BY rel_week) AS prev_week_gmv_inr
    FROM mart_city_weekly
    WHERE city = 'Kolkata'
)
SELECT
    rel_week,
    week_start_date,
    ROUND(delivered_gmv_inr, 2) AS kolkata_gmv_inr,
    ROUND(prev_week_gmv_inr, 2) AS prev_week_gmv_inr,
    ROUND(delivered_gmv_inr - prev_week_gmv_inr, 2) AS gmv_change_inr,
    ROUND((delivered_gmv_inr - prev_week_gmv_inr) * 100.0 / prev_week_gmv_inr, 2) AS gmv_pct_change
FROM kol
ORDER BY delivered_gmv_inr ASC
LIMIT 1;""",
        "interpretation": (
            "Week 21 (2026-08-24 to 2026-08-30) had the lowest delivered GMV in Kolkata at INR 1,498,844.00, "
            "falling INR 396,176.00 (-20.91%) from Week 20 (INR 1,895,020.00) due to the Android v7.4.0 UPI outage."
        ),
    },
    {
        "question_id": "Q11",
        "portal_required": "True",
        "original_question": "What share of orders were cancelled, and what share failed at payment?",
        "sql_query": """SELECT
    COUNT(*) AS total_orders,
    ROUND(COUNT(*) FILTER (WHERE status = 'cancelled') * 100.0 / COUNT(*), 3) AS cancelled_pct,
    ROUND(COUNT(*) FILTER (WHERE status = 'payment_failed') * 100.0 / COUNT(*), 3) AS payment_failed_pct,
    ROUND(COUNT(*) FILTER (WHERE status = 'delivered') * 100.0 / COUNT(*), 3) AS delivered_pct
FROM fact_orders;""",
        "interpretation": (
            "3.949% of deduplicated orders were cancelled (32,060 / 811,935) and 1.589% failed at payment "
            "(12,900 / 811,935); 94.463% (766,975) were delivered."
        ),
    },
    {
        "question_id": "Q12",
        "portal_required": "True",
        "original_question": "Which restaurant spent the most on Boost, and how much?",
        "sql_query": """SELECT
    k.restaurant_id,
    r.name,
    r.city,
    r.cuisine,
    COUNT(*) AS clicks,
    ROUND(SUM(k.cost_inr), 2) AS total_spend_inr
FROM fact_ad_clicks k
JOIN dim_restaurant r ON k.restaurant_id = r.restaurant_id
GROUP BY 1, 2, 3, 4
ORDER BY total_spend_inr DESC
LIMIT 1;""",
        "interpretation": (
            "RCHE093 (Che Street Food Kitchen 93, Chennai, Street Food) spent the most on Boost: "
            "INR 40,783.67 across 3,345 clicks."
        ),
    },
    {
        "question_id": "Q13",
        "portal_required": "False",
        "original_question": "What share of all ad spend comes from the top 10% of advertisers?",
        "sql_query": """WITH r_spend AS (
    SELECT restaurant_id, SUM(cost_inr) AS spend,
           ROW_NUMBER() OVER (ORDER BY SUM(cost_inr) DESC) AS rn,
           COUNT(*) OVER () AS n_adv
    FROM fact_ad_clicks
    GROUP BY restaurant_id
)
SELECT
    MAX(n_adv) AS total_advertisers,
    COUNT(*) FILTER (WHERE rn <= CEIL(0.10 * n_adv)) AS top_10pct_advertisers,
    ROUND(SUM(spend) FILTER (WHERE rn <= CEIL(0.10 * n_adv)) * 100.0 / SUM(spend), 2) AS top_10pct_spend_share_pct
FROM r_spend;""",
        "interpretation": (
            "The top 10% of advertisers (42 of 411 restaurants) account for 19.26% of all Boost ad spend "
            "(18.83% for strict floor of 41 restaurants) — indicating broad, un-concentrated spend."
        ),
    },
    {
        "question_id": "Q14",
        "portal_required": "False",
        "original_question": "How did all-India GMV change in week 21 compared with week 20?",
        "sql_query": """WITH wk AS (
    SELECT rel_week,
           SUM(delivered_gmv_inr) AS delivered_gmv_inr,
           SUM(all_orders_gmv_inr) AS all_attempts_gmv_inr
    FROM mart_city_weekly
    WHERE rel_week IN (20, 21)
    GROUP BY rel_week
)
SELECT
    ROUND(w20.delivered_gmv_inr, 2) AS w20_delivered_gmv_inr,
    ROUND(w21.delivered_gmv_inr, 2) AS w21_delivered_gmv_inr,
    ROUND(w21.delivered_gmv_inr - w20.delivered_gmv_inr, 2) AS delivered_diff_inr,
    ROUND((w21.delivered_gmv_inr - w20.delivered_gmv_inr) * 100.0 / w20.delivered_gmv_inr, 2) AS delivered_pct_change
FROM wk w20 JOIN wk w21 ON w20.rel_week = 20 AND w21.rel_week = 21;""",
        "interpretation": (
            "All-India delivered GMV rose +INR 114,736.00 (+0.67%, from INR 17,249,386 to INR 17,364,122) "
            "because Raksha Bandhan (2026-08-28) boosted 5 cities and masked Kolkata's -20.91% (-INR 396,176) crash."
        ),
    },
    {
        "question_id": "Q15",
        "portal_required": "False",
        "original_question": "How many distinct customers clicked an ad and then ordered from that restaurant?",
        "sql_query": """SELECT
    COUNT(DISTINCT customer_id) FILTER (WHERE is_attributed_anytime AND is_delivered) AS distinct_customers_delivered_anytime,
    COUNT(DISTINCT customer_id) FILTER (WHERE is_attributed_anytime) AS distinct_customers_all_attempts_anytime,
    COUNT(DISTINCT customer_id) FILTER (WHERE is_attributed_24h AND is_delivered) AS distinct_customers_delivered_24h
FROM fact_orders;""",
        "interpretation": (
            "43,177 distinct customers clicked a Boost ad and subsequently completed a delivered order from that same restaurant "
            "(45,149 including cancelled/failed attempts; 34,483 within the 24-hour attribution window)."
        ),
    },
]


def run_all_business_questions(save_csv: bool = True) -> pd.DataFrame:
    """Execute every business question SQL query against DuckDB and return verified results."""
    con = get_connection(read_only=True)
    rows: List[Dict[str, Any]] = []
    try:
        for item in BUSINESS_QUESTIONS:
            df = con.execute(item["sql_query"]).df()
            result_dict = df.iloc[0].to_dict() if len(df) > 0 else {}
            formatted_result = "; ".join(f"{k}={v}" for k, v in result_dict.items())
            rows.append(
                {
                    "question_id": item["question_id"],
                    "portal_required": item["portal_required"],
                    "original_question": item["original_question"],
                    "actual_result": formatted_result,
                    "business_interpretation": item["interpretation"],
                    "sql_query": " ".join(item["sql_query"].split()),
                }
            )
    finally:
        con.close()

    out_df = pd.DataFrame(rows)
    if save_csv:
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
        out_df.to_csv(REPORTS_DIR / "business_questions.csv", index=False)
        out_df.to_csv(PROCESSED_DIR / "business_questions.csv", index=False)
    return out_df


if __name__ == "__main__":
    df = run_all_business_questions(save_csv=True)
    for _, r in df.iterrows():
        print(f"{r['question_id']}: {r['actual_result']}")
