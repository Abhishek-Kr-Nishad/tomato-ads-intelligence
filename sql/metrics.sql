-- ============================================================================
-- TOMATO ADS INTELLIGENCE — CORE METRIC QUERIES (DuckDB SQL)
-- Consistent with semantic_layer/metrics.yml
-- ============================================================================

-- 1. Executive KPI Summary (no fan-out joins across fact tables)
WITH order_kpis AS (
    SELECT
        COUNT(*) AS total_order_attempts,
        COUNT(*) FILTER (WHERE is_delivered) AS delivered_orders,
        COUNT(*) FILTER (WHERE status = 'cancelled') AS cancelled_orders,
        COUNT(*) FILTER (WHERE status = 'payment_failed') AS payment_failed_orders,
        SUM(items_value_inr) FILTER (WHERE is_delivered) AS delivered_gmv_inr,
        SUM(items_value_inr) AS gross_attempt_gmv_inr,
        SUM(net_order_value_inr) FILTER (WHERE is_delivered) AS net_gmv_inr,
        AVG(items_value_inr) FILTER (WHERE is_delivered) AS aov_inr,
        COUNT(*) FILTER (WHERE is_attributed_24h AND is_delivered) AS attributed_orders_24h,
        SUM(items_value_inr) FILTER (WHERE is_attributed_24h AND is_delivered) AS attributed_gmv_24h_inr
    FROM fact_orders
),
ad_kpis AS (
    SELECT
        SUM(impressions) AS impressions,
        SUM(viewable_impressions) AS viewable_impressions,
        SUM(clicks) AS clicks,
        SUM(ad_spend_inr) AS ad_spend_inr
    FROM fact_ad_daily
)
SELECT
    o.*,
    a.impressions,
    a.viewable_impressions,
    a.clicks,
    a.ad_spend_inr,
    CAST(a.clicks AS DOUBLE) / NULLIF(a.impressions, 0) AS ctr,
    CAST(o.attributed_orders_24h AS DOUBLE) / NULLIF(a.clicks, 0) AS conversion_rate,
    o.attributed_gmv_24h_inr / NULLIF(a.ad_spend_inr, 0) AS attributed_roas,
    a.ad_spend_inr / NULLIF(a.clicks, 0) AS cpc_inr,
    a.ad_spend_inr / NULLIF(o.attributed_orders_24h, 0) AS cost_per_attributed_order_inr
FROM order_kpis o
CROSS JOIN ad_kpis a;

-- 2. City-level Performance Summary
WITH o_city AS (
    SELECT
        city,
        COUNT(*) FILTER (WHERE is_delivered) AS delivered_orders,
        SUM(items_value_inr) FILTER (WHERE is_delivered) AS delivered_gmv_inr,
        COUNT(*) FILTER (WHERE is_attributed_24h AND is_delivered) AS attributed_orders_24h,
        SUM(items_value_inr) FILTER (WHERE is_attributed_24h AND is_delivered) AS attributed_gmv_24h_inr
    FROM fact_orders
    GROUP BY city
),
a_city AS (
    SELECT
        city,
        SUM(impressions) AS impressions,
        SUM(clicks) AS clicks,
        SUM(ad_spend_inr) AS ad_spend_inr
    FROM fact_ad_daily
    GROUP BY city
)
SELECT
    dc.city,
    dc.launch_cohort,
    o.delivered_orders,
    o.delivered_gmv_inr,
    a.impressions,
    a.clicks,
    a.ad_spend_inr,
    o.attributed_orders_24h,
    o.attributed_gmv_24h_inr,
    CAST(a.clicks AS DOUBLE) / NULLIF(a.impressions, 0) AS ctr,
    CAST(o.attributed_orders_24h AS DOUBLE) / NULLIF(a.clicks, 0) AS conversion_rate,
    o.attributed_gmv_24h_inr / NULLIF(a.ad_spend_inr, 0) AS attributed_roas
FROM dim_city dc
JOIN o_city o USING (city)
JOIN a_city a USING (city)
ORDER BY attributed_roas DESC;
