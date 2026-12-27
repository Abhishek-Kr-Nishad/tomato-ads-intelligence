-- ============================================================================
-- TOMATO ADS INTELLIGENCE — REPRODUCIBLE SQL FOR ALL 15 BUSINESS QUESTIONS
-- Executes cleanly against database/tomato_ads.duckdb (star schema)
-- ============================================================================

-- Q01: What was total GMV over the six months?
SELECT
    ROUND(SUM(items_value_inr) FILTER (WHERE is_delivered), 2) AS delivered_gmv_inr,
    ROUND(SUM(items_value_inr), 2) AS gross_attempt_gmv_inr,
    ROUND(SUM(net_order_value_inr) FILTER (WHERE is_delivered), 2) AS net_delivered_gmv_inr
FROM fact_orders;

-- Q02: How many restaurants ran Boost at least once?
SELECT
    COUNT(DISTINCT restaurant_id) AS boost_restaurants,
    (SELECT COUNT(*) FROM dim_restaurant) AS total_restaurants,
    ROUND(COUNT(DISTINCT restaurant_id) * 100.0 / (SELECT COUNT(*) FROM dim_restaurant), 2) AS adoption_pct
FROM dim_campaign;

-- Q03: What is the overall CTR of Boost?
WITH c AS (SELECT COUNT(*) AS clicks FROM fact_ad_clicks),
     i AS (SELECT SUM(impressions) AS impressions, SUM(viewable_impressions) AS viewable_impressions FROM fact_ad_impressions)
SELECT
    c.clicks,
    i.impressions,
    i.viewable_impressions,
    ROUND(c.clicks * 100.0 / i.impressions, 4) AS ctr_pct,
    ROUND(c.clicks * 100.0 / i.viewable_impressions, 4) AS viewable_ctr_pct
FROM c CROSS JOIN i;

-- Q04: What share of Boost clicks led to an order?
WITH attr AS (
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
FROM attr CROSS JOIN clk;

-- Q05: What was total ad spend?
SELECT
    ROUND(SUM(cost_inr), 2) AS total_ad_spend_inr,
    ROUND(SUM(cost_inr) FILTER (WHERE is_in_campaign_window), 2) AS in_window_ad_spend_inr,
    COUNT(*) AS total_clicks,
    ROUND(AVG(cost_inr), 2) AS avg_cpc_inr
FROM fact_ad_clicks;

-- Q06: What is the ROAS of Boost the way sales measures it?
WITH attr AS (
    SELECT SUM(items_value_inr) FILTER (WHERE is_attributed_24h AND is_delivered) AS attributed_gmv_24h_inr
    FROM fact_orders
),
sp AS (SELECT SUM(cost_inr) AS ad_spend_inr FROM fact_ad_clicks)
SELECT
    ROUND(attr.attributed_gmv_24h_inr, 2) AS attributed_gmv_24h_inr,
    ROUND(sp.ad_spend_inr, 2) AS ad_spend_inr,
    ROUND(attr.attributed_gmv_24h_inr / sp.ad_spend_inr, 4) AS sales_attributed_roas
FROM attr CROSS JOIN sp;

-- Q07: Which city has the highest CTR?
SELECT
    city,
    SUM(clicks) AS clicks,
    SUM(impressions) AS impressions,
    ROUND(SUM(clicks) * 100.0 / NULLIF(SUM(impressions), 0), 3) AS ctr_pct
FROM fact_ad_daily
GROUP BY city
ORDER BY ctr_pct DESC
LIMIT 1;

-- Q08: Which cuisine converts clicks to orders best?
WITH ad_c AS (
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
LIMIT 1;

-- Q09: After launch, is the average order value different at restaurants that ran Boost?
SELECT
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
WHERE o.is_post_city_launch;

-- Q10: Which week had the lowest GMV in Kolkata, and by how much did it fall?
WITH kol AS (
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
LIMIT 1;

-- Q11: What share of orders were cancelled, and what share failed at payment?
SELECT
    COUNT(*) AS total_orders,
    ROUND(COUNT(*) FILTER (WHERE status = 'cancelled') * 100.0 / COUNT(*), 3) AS cancelled_pct,
    ROUND(COUNT(*) FILTER (WHERE status = 'payment_failed') * 100.0 / COUNT(*), 3) AS payment_failed_pct,
    ROUND(COUNT(*) FILTER (WHERE status = 'delivered') * 100.0 / COUNT(*), 3) AS delivered_pct
FROM fact_orders;

-- Q12: Which restaurant spent the most on Boost, and how much?
SELECT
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
LIMIT 1;

-- Q13: What share of all ad spend comes from the top 10% of advertisers?
WITH r_spend AS (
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
FROM r_spend;

-- Q14: How did all-India GMV change in week 21 compared with week 20?
WITH wk AS (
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
FROM wk w20 JOIN wk w21 ON w20.rel_week = 20 AND w21.rel_week = 21;

-- Q15: How many distinct customers clicked an ad and then ordered from that restaurant?
SELECT
    COUNT(DISTINCT customer_id) FILTER (WHERE is_attributed_anytime AND is_delivered) AS distinct_customers_delivered_anytime,
    COUNT(DISTINCT customer_id) FILTER (WHERE is_attributed_anytime) AS distinct_customers_all_attempts_anytime,
    COUNT(DISTINCT customer_id) FILTER (WHERE is_attributed_24h AND is_delivered) AS distinct_customers_delivered_24h
FROM fact_orders;
