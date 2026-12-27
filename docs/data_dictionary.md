# Data Dictionary & Analytical Model Documentation

## Star Schema Grain & Relationships

| Table | Role | Grain | Row Count | Primary Key |
|---|---|---|---|---|
| `dim_city` | Dimension | 1 row per canonical city | 9 | `city` |
| `dim_date` | Dimension | 1 row per calendar day (2026-04-06 to 2026-10-04) | 182 | `date_id` |
| `dim_restaurant` | Dimension | 1 row per restaurant | 1,080 | `restaurant_id` |
| `dim_campaign` | Dimension | 1 row per Boost campaign | 411 | `campaign_id` |
| `dim_calendar` | Context | 1 row per city x day | 1,638 | `(date_id, city)` |
| `fact_sessions` | Fact | 1 row per city x day x platform x app_version | 4,920 | — |
| `fact_ad_impressions` | Fact | 1 row per campaign x day | 30,821 | `(campaign_id, date_id)` |
| `fact_ad_clicks` | Fact | 1 row per Boost click | 804,876 | `click_id` |
| `fact_orders` | Fact | 1 row per deduplicated order | 811,935 | `order_id` |
| `fact_ad_daily` | Aggregate Fact | 1 row per campaign x day (no fan-out joins) | 30,821+ | `(campaign_id, date_id)` |
| `mart_restaurant_weekly` | Analytical Mart | 1 row per restaurant x week (1,080 x 26) | 28,080 | `(restaurant_id, rel_week)` |
| `mart_city_weekly` | Analytical Mart | 1 row per city x week (9 x 26) | 234 | `(city, rel_week)` |

## Join & Fan-Out Prevention Rules

- Never join `fact_ad_clicks` directly to `fact_orders` or `fact_ad_impressions` in downstream metrics queries.
- Last-click 24h (`<= 86,400s`), 48h, 7d, and anytime attribution flags are resolved once during ETL onto `fact_orders` (`attributed_click_id`, `attributed_campaign_id`, `is_attributed_24h`), preventing order double-counting.
- Ad impressions, clicks, spend, and 24h attributed outcomes are pre-aligned at `(campaign_id, date_id)` grain inside `fact_ad_daily`.
