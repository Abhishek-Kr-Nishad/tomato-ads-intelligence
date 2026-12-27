-- ============================================================================
-- TOMATO ADS INTELLIGENCE — DUCKDB STAR SCHEMA DDL
-- Grain & Referential Integrity enforced during ETL in src/database.py
-- ============================================================================

-- 1. Dimension: Cities (9 canonical cities + staggered launch cohorts)
CREATE OR REPLACE TABLE dim_city (
    city            VARCHAR PRIMARY KEY,
    launch_date     DATE NOT NULL,
    launch_cohort   VARCHAR NOT NULL, -- 'Early (Jun 1)' or 'Late (Jul 27)'
    launch_week     INTEGER NOT NULL,
    is_early_cohort BOOLEAN NOT NULL
);

-- 2. Dimension: Dates (182 days: 2026-04-06 Mon to 2026-10-04 Sun = 26 exact weeks)
CREATE OR REPLACE TABLE dim_date (
    date_id         DATE PRIMARY KEY,
    rel_week        INTEGER NOT NULL, -- 1..26 (Mon-Sun aligned with dataset start)
    iso_week        INTEGER NOT NULL,
    year_month      VARCHAR NOT NULL,
    day_of_week     INTEGER NOT NULL, -- 0=Sun..6=Sat or DuckDB ISODOW 1=Mon..7=Sun
    day_name        VARCHAR NOT NULL,
    is_weekend      BOOLEAN NOT NULL,
    week_start_date DATE NOT NULL,
    week_end_date   DATE NOT NULL
);

-- 3. Dimension: Restaurants (1,080 unique restaurants)
CREATE OR REPLACE TABLE dim_restaurant (
    restaurant_id       VARCHAR PRIMARY KEY,
    name                VARCHAR NOT NULL,
    city                VARCHAR NOT NULL,
    cuisine             VARCHAR NOT NULL,
    rating              DOUBLE NOT NULL,
    rating_band         VARCHAR NOT NULL,
    avg_item_price      INTEGER NOT NULL,
    onboarded_at        DATE NOT NULL,
    ever_ran_boost      BOOLEAN NOT NULL,
    launch_cohort       VARCHAR NOT NULL,
    city_launch_date    DATE NOT NULL
);

-- 4. Dimension: Campaigns (411 Boost campaigns)
CREATE OR REPLACE TABLE dim_campaign (
    campaign_id             VARCHAR PRIMARY KEY,
    restaurant_id           VARCHAR NOT NULL,
    city                    VARCHAR NOT NULL,
    cuisine                 VARCHAR NOT NULL,
    start_date              DATE NOT NULL,
    end_date                DATE NOT NULL,
    duration_days           INTEGER NOT NULL,
    cpc_bid_inr             DOUBLE NOT NULL,
    daily_budget_inr        INTEGER NOT NULL,
    planned_budget_inr      DOUBLE NOT NULL,
    objective               VARCHAR NOT NULL,
    launch_cohort           VARCHAR NOT NULL
);

-- 5. Dimension / Context: City-Day Calendar (1,638 rows: 9 cities x 182 days)
CREATE OR REPLACE TABLE dim_calendar (
    date_id         DATE NOT NULL,
    city            VARCHAR NOT NULL,
    rel_week        INTEGER NOT NULL,
    rain_mm         DOUBLE NOT NULL,
    is_heavy_rain   BOOLEAN NOT NULL,
    is_festival     BOOLEAN NOT NULL,
    festival_name   VARCHAR,
    PRIMARY KEY (date_id, city)
);

-- 6. Fact: App Sessions (4,920 rows: city x date x platform x app_version)
CREATE OR REPLACE TABLE fact_sessions (
    city            VARCHAR NOT NULL,
    date_id         DATE NOT NULL,
    rel_week        INTEGER NOT NULL,
    platform        VARCHAR NOT NULL,
    app_version     VARCHAR NOT NULL,
    sessions        INTEGER NOT NULL
);

-- 7. Fact: Ad Impressions (30,821 rows: campaign x date)
CREATE OR REPLACE TABLE fact_ad_impressions (
    campaign_id             VARCHAR NOT NULL,
    restaurant_id           VARCHAR NOT NULL,
    city                    VARCHAR NOT NULL,
    date_id                 DATE NOT NULL,
    rel_week                INTEGER NOT NULL,
    impressions             INTEGER NOT NULL,
    viewable_impressions    INTEGER NOT NULL,
    is_in_campaign_window   BOOLEAN NOT NULL,
    PRIMARY KEY (campaign_id, date_id)
);

-- 8. Fact: Ad Clicks (804,876 rows: 1 row per click)
CREATE OR REPLACE TABLE fact_ad_clicks (
    click_id                VARCHAR PRIMARY KEY,
    restaurant_id           VARCHAR NOT NULL,
    customer_id             VARCHAR NOT NULL,
    city                    VARCHAR NOT NULL,
    click_ts                TIMESTAMP NOT NULL,
    click_date              DATE NOT NULL,
    rel_week                INTEGER NOT NULL,
    campaign_id             VARCHAR NOT NULL,
    cost_inr                DOUBLE NOT NULL,
    platform                VARCHAR NOT NULL,
    is_in_campaign_window   BOOLEAN NOT NULL
);

-- 9. Fact: Orders (811,935 deduplicated unique orders)
-- Pre-enriched with last-click attribution fields (24h, 48h, 7d, anytime) to prevent fan-out joins!
CREATE OR REPLACE TABLE fact_orders (
    order_id                VARCHAR PRIMARY KEY,
    restaurant_id           VARCHAR NOT NULL,
    customer_id             VARCHAR,
    city                    VARCHAR NOT NULL,
    order_ts                TIMESTAMP NOT NULL,
    order_date              DATE NOT NULL,
    rel_week                INTEGER NOT NULL,
    platform                VARCHAR NOT NULL,
    app_version             VARCHAR NOT NULL,
    payment_method          VARCHAR NOT NULL,
    items_value_inr         DOUBLE NOT NULL,
    delivery_fee_inr        INTEGER NOT NULL,
    discount_inr            DOUBLE NOT NULL,
    net_order_value_inr     DOUBLE NOT NULL,
    status                  VARCHAR NOT NULL,
    is_delivered            BOOLEAN NOT NULL,
    attributed_click_id     VARCHAR,
    attributed_campaign_id  VARCHAR,
    click_to_order_seconds  DOUBLE,
    is_attributed_24h       BOOLEAN NOT NULL,
    is_attributed_48h       BOOLEAN NOT NULL,
    is_attributed_7d        BOOLEAN NOT NULL,
    is_attributed_anytime   BOOLEAN NOT NULL,
    is_post_city_launch     BOOLEAN NOT NULL
);

-- 10. Pre-aggregated Fact: Campaign x Day Spend & Attribution (for fast non-fan-out dashboard & AI queries)
CREATE OR REPLACE TABLE fact_ad_daily (
    campaign_id             VARCHAR NOT NULL,
    restaurant_id           VARCHAR NOT NULL,
    city                    VARCHAR NOT NULL,
    cuisine                 VARCHAR NOT NULL,
    objective               VARCHAR NOT NULL,
    date_id                 DATE NOT NULL,
    rel_week                INTEGER NOT NULL,
    impressions             BIGINT NOT NULL,
    viewable_impressions    BIGINT NOT NULL,
    clicks                  BIGINT NOT NULL,
    ad_spend_inr            DOUBLE NOT NULL,
    daily_budget_inr        INTEGER NOT NULL,
    attributed_orders_24h   BIGINT NOT NULL,
    attributed_gmv_24h      DOUBLE NOT NULL,
    PRIMARY KEY (campaign_id, date_id)
);

-- 11. Analytical View: Restaurant Weekly Panel (28,080 rows = 1,080 restaurants x 26 weeks)
CREATE OR REPLACE TABLE mart_restaurant_weekly (
    restaurant_id           VARCHAR NOT NULL,
    name                    VARCHAR NOT NULL,
    city                    VARCHAR NOT NULL,
    cuisine                 VARCHAR NOT NULL,
    rating                  DOUBLE NOT NULL,
    rating_band             VARCHAR NOT NULL,
    ever_ran_boost          BOOLEAN NOT NULL,
    launch_cohort           VARCHAR NOT NULL,
    is_early_cohort         BOOLEAN NOT NULL,
    rel_week                INTEGER NOT NULL,
    week_start_date         DATE NOT NULL,
    is_city_post_launch     BOOLEAN NOT NULL,
    is_campaign_active      BOOLEAN NOT NULL,
    total_orders            BIGINT NOT NULL,
    delivered_orders        BIGINT NOT NULL,
    cancelled_orders        BIGINT NOT NULL,
    payment_failed_orders   BIGINT NOT NULL,
    delivered_gmv_inr       DOUBLE NOT NULL,
    all_orders_gmv_inr      DOUBLE NOT NULL,
    attributed_orders_24h   BIGINT NOT NULL,
    attributed_gmv_24h_inr  DOUBLE NOT NULL,
    impressions             BIGINT NOT NULL,
    clicks                  BIGINT NOT NULL,
    ad_spend_inr            DOUBLE NOT NULL,
    sum_rain_mm             DOUBLE NOT NULL,
    festival_days           INTEGER NOT NULL,
    PRIMARY KEY (restaurant_id, rel_week)
);

-- 12. Analytical View: City Weekly Panel (234 rows = 9 cities x 26 weeks)
CREATE OR REPLACE TABLE mart_city_weekly (
    city                    VARCHAR NOT NULL,
    launch_cohort           VARCHAR NOT NULL,
    is_early_cohort         BOOLEAN NOT NULL,
    launch_week             INTEGER NOT NULL,
    is_treated_week         BOOLEAN NOT NULL,
    rel_week                INTEGER NOT NULL,
    week_start_date         DATE NOT NULL,
    sessions                BIGINT NOT NULL,
    total_orders            BIGINT NOT NULL,
    delivered_orders        BIGINT NOT NULL,
    cancelled_orders        BIGINT NOT NULL,
    payment_failed_orders   BIGINT NOT NULL,
    delivered_gmv_inr       DOUBLE NOT NULL,
    all_orders_gmv_inr      DOUBLE NOT NULL,
    attributed_orders_24h   BIGINT NOT NULL,
    attributed_gmv_24h_inr  DOUBLE NOT NULL,
    impressions             BIGINT NOT NULL,
    clicks                  BIGINT NOT NULL,
    ad_spend_inr            DOUBLE NOT NULL,
    sum_rain_mm             DOUBLE NOT NULL,
    festival_days           INTEGER NOT NULL,
    PRIMARY KEY (city, rel_week)
);
