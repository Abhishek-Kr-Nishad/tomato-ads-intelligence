-- ============================================================================
-- TOMATO ADS INTELLIGENCE — WEEK 21 GMV ROOT-CAUSE SQL INVESTIGATION
-- ============================================================================

-- 1. All-India vs City-by-City Week 20 vs Week 21 Delivered GMV Bridge
WITH wk AS (
    SELECT
        city,
        rel_week,
        sessions,
        total_orders AS attempts,
        delivered_orders,
        cancelled_orders,
        payment_failed_orders,
        delivered_gmv_inr,
        all_orders_gmv_inr,
        sum_rain_mm,
        festival_days
    FROM mart_city_weekly
    WHERE rel_week IN (20, 21)
)
SELECT
    w20.city,
    ROUND(w20.delivered_gmv_inr, 2) AS w20_gmv_inr,
    ROUND(w21.delivered_gmv_inr, 2) AS w21_gmv_inr,
    ROUND(w21.delivered_gmv_inr - w20.delivered_gmv_inr, 2) AS gmv_diff_inr,
    ROUND((w21.delivered_gmv_inr - w20.delivered_gmv_inr) * 100.0 / w20.delivered_gmv_inr, 2) AS gmv_pct_change,
    w20.payment_failed_orders AS w20_payment_failed,
    w21.payment_failed_orders AS w21_payment_failed,
    w21.festival_days AS w21_festival_days
FROM wk w20
JOIN wk w21 ON w20.city = w21.city AND w20.rel_week = 20 AND w21.rel_week = 21
ORDER BY gmv_diff_inr ASC;

-- 2. Kolkata Android App Version x Payment Method Failure Breakdown (Week 21)
SELECT
    platform,
    app_version,
    payment_method,
    COUNT(*) AS order_attempts,
    COUNT(*) FILTER (WHERE is_delivered) AS delivered_orders,
    COUNT(*) FILTER (WHERE status = 'cancelled') AS cancelled_orders,
    COUNT(*) FILTER (WHERE status = 'payment_failed') AS payment_failed_orders,
    ROUND(COUNT(*) FILTER (WHERE status = 'payment_failed') * 100.0 / COUNT(*), 2) AS payment_fail_pct,
    ROUND(COALESCE(SUM(items_value_inr) FILTER (WHERE status = 'payment_failed'), 0.0), 2) AS failed_gmv_inr
FROM fact_orders
WHERE city = 'Kolkata' AND rel_week = 21
GROUP BY 1, 2, 3
ORDER BY payment_failed_orders DESC;

-- 3. Kolkata Week 21 Daily Rollout & Hotfix Timeline
SELECT
    o.order_date,
    STRING_AGG(DISTINCT CASE WHEN o.platform = 'android' THEN o.app_version END, ', ') AS android_versions,
    COUNT(*) AS attempts,
    COUNT(*) FILTER (WHERE o.is_delivered) AS delivered_orders,
    COUNT(*) FILTER (WHERE o.status = 'payment_failed') AS payment_failed_orders,
    ROUND(SUM(o.items_value_inr) FILTER (WHERE o.is_delivered), 2) AS delivered_gmv_inr,
    ROUND(COALESCE(SUM(o.items_value_inr) FILTER (WHERE o.status = 'payment_failed'), 0.0), 2) AS failed_gmv_inr
FROM fact_orders o
WHERE o.city = 'Kolkata' AND o.rel_week = 21
GROUP BY o.order_date
ORDER BY o.order_date;
