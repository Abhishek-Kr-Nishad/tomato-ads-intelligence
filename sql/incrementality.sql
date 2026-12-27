-- ============================================================================
-- TOMATO ADS INTELLIGENCE — INCREMENTALITY PANEL & DiD DATA EXTRACTIONS
-- ============================================================================

-- 1. Clean 2x2 Pre/Post City-Cohort Summary (Weeks 1-16, uncontaminated by Late launch)
SELECT
    launch_cohort,
    CASE WHEN rel_week <= 8 THEN 'Pre-Launch (W1-W8)' ELSE 'Early-Live (W9-W16)' END AS period,
    COUNT(*) AS city_weeks,
    AVG(delivered_orders) AS avg_city_week_orders,
    AVG(delivered_gmv_inr) AS avg_city_week_gmv_inr,
    AVG(sessions) AS avg_city_week_sessions,
    SUM(ad_spend_inr) AS total_ad_spend_inr,
    SUM(attributed_gmv_24h_inr) AS total_attributed_gmv_inr
FROM mart_city_weekly
WHERE rel_week <= 16
GROUP BY 1, 2
ORDER BY 1, 2;

-- 2. Restaurant Adopter vs Non-Adopter Selection-Bias Diagnostic (W1-W8 vs W9-W16 vs W17-W26)
SELECT
    launch_cohort,
    ever_ran_boost,
    CASE
        WHEN rel_week BETWEEN 1 AND 8 THEN 'P1_PreAll (W1-8)'
        WHEN rel_week BETWEEN 9 AND 16 THEN 'P2_EarlyOnly (W9-16)'
        ELSE 'P3_AllLive (W17-26)'
    END AS period,
    COUNT(DISTINCT restaurant_id) AS restaurants,
    AVG(delivered_orders) AS avg_orders_per_rest_wk,
    AVG(delivered_gmv_inr) AS avg_gmv_per_rest_wk,
    SUM(ad_spend_inr) AS ad_spend_inr
FROM mart_restaurant_weekly
GROUP BY 1, 2, 3
ORDER BY 1, 2, 3;

-- 3. City-Week Analytical Panel (exported to statsmodels in src/incrementality.py)
SELECT
    city,
    launch_cohort,
    is_early_cohort,
    launch_week,
    is_treated_week,
    rel_week,
    sessions,
    delivered_orders,
    delivered_gmv_inr,
    ad_spend_inr,
    sum_rain_mm,
    festival_days,
    (city = 'Kolkata' AND rel_week = 21) AS is_kolkata_w21_outage
FROM mart_city_weekly
ORDER BY city, rel_week;
