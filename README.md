# Tomato Ads Intelligence — Is Boost Advertising Actually Incremental?

> **India AI Round 2 Assessment (Data Analyst — Gen AI)**  
> End-to-end causal incrementality audit, Week-21 anomaly root-cause investigation, DuckDB analytical star schema, FastAPI read-only AI Analyst, one-page CFO memorandum, and multi-page Streamlit SaaS application.

---

## 1. Business Problem

Tomato's advertising sales team promotes **Boost** (cost-per-click promoted restaurant listings) at a claimed **~3x Return on Ad Spend (ROAS)**. Leadership and restaurant partners need an objective, empirical answer to three core questions:

1. **Incrementality:** Does Boost actually generate net-new orders and GMV, or does last-click attribution primarily take credit for organic orders from high-intent returning customers?
2. **Week-21 Anomaly:** What caused the sudden Week-21 GMV plunge in Kolkata (and why did national aggregates mask it)?
3. **Decision Support & Self-Serve Analytics:** How should Tomato reprice, target, and optimize Boost, and can business teams query verified metrics via natural language safely?

**Executive Verdict:** Boost generates statistically significant positive incremental orders (**10,263 orders**, `p < 0.0001`) and GMV (**INR 54.36 L**), but true causal **Incremental ROAS is only 0.70x** (95% CI: `0.42x–0.97x`; `0.56x` in clean W1–W16 DiD) — **far below 1.0x break-even and Sales' claimed 3.0x** (`3.12x` attributed ROAS). Roughly **75.7%** of attributed orders would have occurred organically.

---

## 2. Dataset & Source

- **Source Archive:** `tomato_ads_v1.zip` (6 April – 4 October 2026; 26 exact Mon–Sun weeks; 9 Indian cities; IST timestamps).
- **Scale:** **1,656,881 raw rows** across 7 CSV tables (`813,135` orders, `804,876` ad clicks, `30,821` campaign-day impressions, `4,920` app sessions, `1,638` city-day calendar rows, `1,080` restaurants, `411` Boost campaigns).
- **Staggered Rollout:**
  - **Early Cohort (1 Jun 2026 / Week 9):** Bengaluru, Hyderabad, Pune, Chennai (4 cities).
  - **Late Cohort (27 Jul 2026 / Week 17):** Mumbai, Delhi, Kolkata, Ahmedabad, Jaipur (5 cities).
- **Data Quality Remediation (verified by 15 automated assertions in `data/processed/data_quality_report.json`):**
  - Deduplicated **1,200** duplicate order records (`1,195` exact duplicates + `5` conflicting city-alias/NULL-customer duplicates) -> **811,935** unique orders.
  - Canonicalized **369** city aliases (`New Delhi`->`Delhi`, `Calcutta`->`Kolkata`, `Bangalore`->`Bengaluru`, `Bombay`->`Mumbai`).
  - Handled **397** orders with NULL `customer_id` (retained in GMV totals; excluded from customer matching).
  - Flagged **368** pre-campaign-start clicks (`INR 3,560.54`) and **271** pre-campaign-start impression-days (`15,400` impressions) via `is_in_campaign_window`.
  - Detected **1,408** campaign-days with minor daily budget soft-cap overspend (avg `INR 49.07`, max `INR 243.00`).

---

## 3. Technology Stack

| Layer | Technology |
|---|---|
| Language & Runtime | Python 3.11 |
| Analytical Warehouse | DuckDB (`sql/schema.sql`, star schema + pre-aggregated marts) |
| Causal & Statistical Modeling | Statsmodels (`OLS` with HC1 & cluster-robust SEs), SciPy, NumPy, Pandas |
| Dashboard Frontend | Streamlit + Plotly |
| Backend API | FastAPI + Uvicorn + Pydantic |
| Semantic Layer & Validation | YAML (`semantic_layer/metrics.yml`) + `sqlglot` AST security guard |
| GenAI / Text-to-SQL | Google Gemini API (`GEMINI_API_KEY`, optional) + deterministic Semantic SQL Engine |
| Reporting & Testing | ReportLab (1-page CFO PDF), Pytest (`13/13` passing, `20/20` AI accuracy) |

---

## 4. Data Architecture

Star schema built cleanly in `src/database.py` (with automated CloudFront download bootstrap if `data/raw/` is missing):

- **Dimensions:** `dim_city` (9), `dim_date` (182), `dim_restaurant` (1,080), `dim_campaign` (411), `dim_calendar` (1,638).
- **Facts:** `fact_orders` (811,935 unique orders with pre-computed last-click attribution columns to prevent fan-out joins), `fact_ad_clicks` (804,876), `fact_ad_impressions` (30,821), `fact_sessions` (4,920), `fact_ad_daily` (campaign × day non-fan-out table).
- **Analytical Marts:** `mart_restaurant_weekly` (28,080 rows) and `mart_city_weekly` (234 rows).
- See [docs/data_dictionary.md](docs/data_dictionary.md) for column-level schema and grain rules.

---

## 5. Metric Definitions (`semantic_layer/metrics.yml`)

- **GMV:** `SUM(items_value_inr)` across `delivered` orders = **INR 440,228,493.00** (`766,975` delivered orders). Gross attempts = `INR 466,038,637.00`; net paid delivered = `INR 438,146,397.00`.
- **Ad Spend:** `SUM(cost_inr)` = **INR 7,774,394.02** across `804,876` clicks (mean CPC **INR 9.66**).
- **CTR:** `Clicks / Served Impressions` = **2.2937%** (`3.5242%` on viewable impressions).
- **Attribution Window & Conversion Rate:** Last-click match on `(customer_id, restaurant_id)` within **24 hours** (`<= 86,400s`) on `delivered` orders. 79.3% of post-click same-restaurant orders convert within 24h before an 81% cliff after 24h. **CVR = 5.240%** (`42,176 / 804,876`).
- **Naive (Attributed) ROAS:** `Attributed Delivered GMV / Ad Spend` = `24,289,200 / 7,774,394.02` = **3.1243x** (reproducing Sales' ~3x metric).
- **Incremental ROAS (iROAS):** Causal net GMV from staggered DiD divided by ad spend = **0.70x** (`0.56x` in clean W1–W16 DiD).

---

## 6. Incrementality Methodology & Results

Naive adopter-vs-non-adopter comparisons fail due to severe self-selection bias: a **placebo DiD** on Late-city future adopters during Weeks 9–16 (before Boost existed there) shows they already grew **+INR 746/restaurant-week (`p < 0.0001`)** faster than non-adopters.

Using the staggered city rollout with city FE, week FE, rainfall, festival, and Week-21 controls:
- **Parallel Trends (Weeks 1–8):** Joint pre-trend F-test passes cleanly (`F = 0.47, p = 0.851` for GMV; `p = 0.906` for orders).
- **Clean 2×2 City DiD (Weeks 1–16, uncontaminated by Late launch):** `+INR 33,290/city-week` (`p = 0.010` HC1; `p = 0.046` city-clustered), `+67.5 orders/city-week` (`p = 0.0004`) -> **iROAS = 0.56x** (95% CI: `0.14x–0.98x`).
- **Full 26-Week Dose-Response DiD (Weeks 1–26):** **iROAS = 0.70x** (95% CI HC1: `0.42x–0.97x`, `p < 0.0001`), **10,263 incremental orders** (`95% CI: 7,220–13,306`), **INR 5,435,883 incremental GMV**.
- **Adopter-Only Panel DiD (411 adopters × 26 weeks):** **iROAS = 0.71x** (95% CI: `0.54x–0.87x`, `p < 0.0001`).
- **Heterogeneity:** Restaurants rated `<=3.7` yield **0.03x iROAS** (`p = 0.80`, zero causal lift) vs `>=4.2` at **0.81x**. Delhi (`1.25x`) and Pizza (`1.12x`) clear break-even; Mumbai (`0.38x`) and Street Food (`0.29x`) destroy value.

---

## 7. Week-21 Root-Cause Findings

- **Kolkata Collapse:** In Week 21 (24–30 Aug 2026), Kolkata delivered GMV plunged **-20.91% (-INR 396,176)** from `INR 1,895,020` (W20) to `INR 1,498,844` (W21) — its lowest week of the 6 months.
- **Why All-India Masked It:** All-India delivered GMV rose **+0.67% (+INR 114,736)** because **Raksha Bandhan (28 Aug)** boosted 5 cities (Pune +10.5%, Mumbai +9.8%, Jaipur +4.4%, Ahmedabad +4.0%, Delhi +3.7%).
- **Exact Planted Root Cause:** LMDI decomposition proves traffic was flat (sessions `-1.43%`), while **order completion collapsed from `94.92%` to `77.59%` (`86.0%` / `-INR 340,526` of the drop)**. Android **`v7.4.0`** (deployed solely in Kolkata 24–29 Aug) experienced a **64.47% UPI payment failure rate (`606 / 940` UPI attempts; `618` total failed orders worth `INR 366,044`)**, compared to `1.24%` on `v7.3.5`. Hotfix **`v7.4.1`** on 30 Aug restored UPI failure rates to `1.92%`.

---

## 8. Dashboard Features (`app.py`)

Six interactive pages in a responsive Tomato-red SaaS layout:
1. **Executive Overview:** 10 KPI cards, 7 interactive Plotly charts, dynamic Date/City/Restaurant/Campaign filters.
2. **Ads Performance:** Campaign/city/restaurant efficiency, waste identification, attribution sensitivity, budget reallocation simulator.
3. **Incrementality Analysis:** Parallel trends, event study CIs, estimator comparison, selection-bias placebo proof, heterogeneous iROAS.
4. **Week 21 Root Cause:** City GMV bridge, LMDI waterfall, daily outage/hotfix timeline, version × payment-method matrix.
5. **Restaurant Dashboard:** Privacy-scoped single-merchant view with campaign KPIs and tailored partner recommendations.
6. **AI Analyst:** Natural-language text-to-SQL interface, SQL viewer, auto-charts, 15 business questions explorer, and data quality audit.

---

## 9. AI Analyst & FastAPI (`api.py`, `src/ai_analyst.py`, `src/security.py`)

- **Security:** AST-level validation via `sqlglot` rejects any non-`SELECT` statement, multi-statement injection, or dangerous DuckDB file/system functions, executing against a read-only DuckDB connection.
- **API Endpoints:** `GET /health`, `GET /docs`, and `POST /api/ask` returning strict JSON `{"answer": str, "value": number|str|null, "sql": str|null}`.
- **Benchmark Accuracy:** **20/20 (100.0%)** across aggregation, filters, city/campaign comparisons, date ranges, joins, incrementality, Week 21, ambiguous clarification, and unsafe write refusals.

---

## 10. Setup Instructions

```bash
git clone https://github.com/Abhishek-Kr-Nishad/tomato-ads-intelligence.git
cd tomato-ads-intelligence
pip install -r requirements.txt

# 1. Build DuckDB star schema (auto-downloads raw dataset if data/raw/ is empty)
python -m src.database

# 2. Run causal incrementality, Week 21, business questions, and CFO memo
python -m src.incrementality
python -m src.root_cause
python -m src.business_questions
python -m src.reporting

# 3. Run automated test suite (13 tests including 20-question AI accuracy)
pytest -v tests/

# 4. Launch Streamlit dashboard and/or FastAPI server
streamlit run app.py
uvicorn api:app --host 0.0.0.0 --port 8000
```

---

## 11. Deliverables & Deployment Links

- **GitHub Repository:** https://github.com/Abhishek-Kr-Nishad/tomato-ads-intelligence
- **Public Streamlit Dashboard:** https://tomato-ads-intelligence.streamlit.app (works without login)
- **FastAPI Backend:** Implemented and verified locally (`api.py`); Streamlit integrates `src/ai_analyst.py` directly on Community Cloud free tier.
- **Full Assessment Report (1-Page CFO Memo + 15 Questions PDF):** [reports/tomato_ads_full_report.pdf](https://github.com/Abhishek-Kr-Nishad/tomato-ads-intelligence/blob/main/reports/tomato_ads_full_report.pdf)
- **One-Page CFO Memo PDF:** [reports/tomato_ads_cfo_memo.pdf](https://github.com/Abhishek-Kr-Nishad/tomato-ads-intelligence/blob/main/reports/tomato_ads_cfo_memo.pdf)
- **Reproducible Business Questions:** [reports/business_questions.csv](reports/business_questions.csv) & [sql/business_questions.sql](sql/business_questions.sql)

---

## 12. Known Limitations

1. **All-Treated Post-W16 Horizon:** Because Late cities launched in Week 17, Weeks 17–26 lack never-treated control cities; long-horizon iROAS relies on spend-intensity variation and adopter-only timing.
2. **Small Number of City Clusters:** City-level cluster-robust inference over 9 cities yields a wider 95% CI (`[0.29x, 1.11x]`) than HC1 (`[0.42x, 0.97x]`).
3. **Free-Tier Hosting Behavior:** Streamlit Community Cloud containers sleep after inactivity (cold startup rebuilds DuckDB in ~12s from the public dataset archive); the standalone FastAPI server is included in the repo and tested locally rather than hosted on a separate paid dyno.
4. **Gemini Optionality:** Without `GEMINI_API_KEY`, the AI Analyst transparently operates via the deterministic Semantic SQL Template Engine rather than an external generative LLM.
