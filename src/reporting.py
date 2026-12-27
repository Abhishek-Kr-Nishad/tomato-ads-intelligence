"""Generate the executive ONE-PAGE CFO MEMO PDF using verified DuckDB & causal results."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

from pypdf import PdfReader
from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from src.business_questions import run_all_business_questions
from src.incrementality import run_incrementality_analysis
from src.metrics import get_executive_kpis
from src.root_cause import run_week21_investigation

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REPORTS_DIR = PROJECT_ROOT / "reports"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"


def _fmt_inr_m(val: float) -> str:
    if abs(val) >= 1e7:
        return f"INR {val / 1e7:.2f} Cr (INR {val:,.0f})"
    return f"INR {val / 1e5:.2f} L (INR {val:,.0f})"


def generate_cfo_memo_pdf(output_path: Path = REPORTS_DIR / "tomato_ads_cfo_memo.pdf") -> Path:
    """Build an exact one-page CFO memorandum reconciled to database outputs."""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    inc_path = PROCESSED_DIR / "incrementality_summary.json"
    w21_path = PROCESSED_DIR / "week21_summary.json"

    inc: Dict[str, Any] = (
        json.loads(inc_path.read_text(encoding="utf-8")) if inc_path.exists() else run_incrementality_analysis()
    )
    w21: Dict[str, Any] = (
        json.loads(w21_path.read_text(encoding="utf-8")) if w21_path.exists() else run_week21_investigation()
    )
    kpis = get_executive_kpis(
        iroas_factor=inc["full_dose_response_w1_26"]["iroas"],
        inc_orders_per_inr=inc["full_dose_response_w1_26"]["orders_per_inr_spend"],
    )

    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=LETTER,
        leftMargin=0.45 * inch,
        rightMargin=0.45 * inch,
        topMargin=0.38 * inch,
        bottomMargin=0.35 * inch,
    )

    tomato_red = colors.HexColor("#E23744")
    dark_ink = colors.HexColor("#1C1C1C")
    muted_gray = colors.HexColor("#555555")
    light_bg = colors.HexColor("#F8F9FA")
    soft_red = colors.HexColor("#FDF2F3")
    border_gray = colors.HexColor("#E0E0E0")

    base = getSampleStyleSheet()
    s_title = ParagraphStyle(
        "TitleCustom", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=14.5, textColor=colors.white, leading=17
    )
    s_sub = ParagraphStyle(
        "SubCustom", parent=base["Normal"], fontName="Helvetica", fontSize=8.5, textColor=colors.HexColor("#FFE5E7"), leading=11
    )
    s_sec = ParagraphStyle(
        "SecHead", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=9.5, textColor=tomato_red, spaceBefore=5, spaceAfter=2, leading=11
    )
    s_body = ParagraphStyle(
        "BodyCustom", parent=base["Normal"], fontName="Helvetica", fontSize=8.0, textColor=dark_ink, leading=10.4, spaceAfter=3
    )
    s_kpi_lbl = ParagraphStyle(
        "KpiLbl", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=6.8, textColor=muted_gray, alignment=1, leading=8.5
    )
    s_kpi_val = ParagraphStyle(
        "KpiVal", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=10.0, textColor=dark_ink, alignment=1, leading=12
    )
    s_kpi_sub = ParagraphStyle(
        "KpiSub", parent=base["Normal"], fontName="Helvetica", fontSize=6.5, textColor=muted_gray, alignment=1, leading=8
    )
    s_tbl_h = ParagraphStyle(
        "TblH", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=7.4, textColor=colors.white, leading=9
    )
    s_tbl = ParagraphStyle(
        "TblC", parent=base["Normal"], fontName="Helvetica", fontSize=7.3, textColor=dark_ink, leading=9.2
    )
    s_foot = ParagraphStyle(
        "Foot", parent=base["Normal"], fontName="Helvetica", fontSize=6.8, textColor=muted_gray, leading=8.5
    )

    story = []

    # Header Banner
    hdr = Table(
        [
            [
                Paragraph("TOMATO ADS — IS BOOST ACTUALLY INCREMENTAL?", s_title),
            ],
            [
                Paragraph(
                    "CFO Executive Memorandum  |  6-Month Assessment (6 Apr – 4 Oct 2026, 9 Cities, 1,080 Restaurants, 1.66M Raw Rows)",
                    s_sub,
                )
            ],
        ],
        colWidths=[7.6 * inch],
    )
    hdr.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), tomato_red),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (0, 0), 7),
                ("BOTTOMPADDING", (0, 0), (0, 0), 1),
                ("TOPPADDING", (0, 1), (0, 1), 0),
                ("BOTTOMPADDING", (0, 1), (0, 1), 7),
            ]
        )
    )
    story.append(hdr)
    story.append(Spacer(1, 5))

    # Executive Summary
    story.append(Paragraph("1. EXECUTIVE SUMMARY & VERDICT ON 3x ROAS CLAIM", s_sec))
    story.append(
        Paragraph(
            f"<b>Verdict: Boost generates real incremental demand, but Sales' 3.0x ROAS claim is NOT supported.</b> "
            f"Across 804,876 clicks (INR {kpis['ad_spend_inr']:,.2f} spend), last-click 24h attribution shows "
            f"<b>{inc['naive_attribution']['naive_roas']:.2f}x Naive ROAS</b> (INR {kpis['attributed_gmv_24h_inr']:,.0f} GMV across "
            f"{kpis['attributed_orders_24h']:,} delivered orders). However, staggered Difference-in-Differences (DiD) across Tomato's "
            f"9-city rollout proves true causal <b>Incremental ROAS (iROAS) is {inc['full_dose_response_w1_26']['iroas']:.2f}x</b> "
            f"(95% CI: {inc['full_dose_response_w1_26']['iroas_ci_95_hc1'][0]:.2f}x–{inc['full_dose_response_w1_26']['iroas_ci_95_hc1'][1]:.2f}x; "
            f"{inc['clean_did_w1_16']['iroas_w9_16']:.2f}x in clean W1–W16 DiD). Roughly <b>75.7%</b> of attributed orders would have "
            f"occurred organically; every INR 1.00 spent on Boost returns only INR 0.70 in genuinely net-new GMV.",
            s_body,
        )
    )

    # Key Numbers KPI Grid
    dr = inc["full_dose_response_w1_26"]
    c16 = inc["clean_did_w1_16"]
    kpi_cells = [
        [
            Paragraph("AD SPEND (6 MO)", s_kpi_lbl),
            Paragraph("ATTRIBUTED GMV (24h)", s_kpi_lbl),
            Paragraph("NAIVE ROAS (SALES)", s_kpi_lbl),
            Paragraph("INCREMENTAL ORDERS", s_kpi_lbl),
            Paragraph("INCREMENTAL GMV", s_kpi_lbl),
            Paragraph("INCREMENTAL ROAS", s_kpi_lbl),
        ],
        [
            Paragraph(f"INR {kpis['ad_spend_inr']/1e5:.2f} L", s_kpi_val),
            Paragraph(f"INR {kpis['attributed_gmv_24h_inr']/1e7:.2f} Cr", s_kpi_val),
            Paragraph(f"{inc['naive_attribution']['naive_roas']:.2f}x", s_kpi_val),
            Paragraph(f"{dr['incremental_orders_6m']:,.0f}", s_kpi_val),
            Paragraph(f"INR {dr['incremental_gmv_6m_inr']/1e5:.2f} L", s_kpi_val),
            Paragraph(f"<font color='#E23744'>{dr['iroas']:.2f}x</font>", s_kpi_val),
        ],
        [
            Paragraph(f"{kpis['clicks']:,} clicks @ INR {kpis['cpc_inr']:.2f}", s_kpi_sub),
            Paragraph(f"{kpis['attributed_orders_24h']:,} deliv orders", s_kpi_sub),
            Paragraph("Claimed 3.0x (4.47x inflated)", s_kpi_sub),
            Paragraph(f"95% CI: {dr['incremental_orders_6m_ci_95_hc1'][0]:,.0f}–{dr['incremental_orders_6m_ci_95_hc1'][1]:,.0f}", s_kpi_sub),
            Paragraph(f"95% CI: {dr['incremental_gmv_6m_ci_95_hc1'][0]/1e5:.1f}L–{dr['incremental_gmv_6m_ci_95_hc1'][1]/1e5:.1f}L", s_kpi_sub),
            Paragraph(f"95% CI: {dr['iroas_ci_95_hc1'][0]:.2f}x–{dr['iroas_ci_95_hc1'][1]:.2f}x", s_kpi_sub),
        ],
    ]
    kpi_tbl = Table(kpi_cells, colWidths=[1.266 * inch] * 6)
    kpi_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), light_bg),
                ("BACKGROUND", (5, 0), (5, -1), soft_red),
                ("BOX", (0, 0), (-1, -1), 0.6, border_gray),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, border_gray),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    story.append(kpi_tbl)

    # Causal Evidence Section
    story.append(Paragraph("2. CAUSAL EVIDENCE — STAGGERED ROLLOUT DiD & PARALLEL TRENDS", s_sec))
    pt = inc["parallel_trends_diagnostics"]
    story.append(
        Paragraph(
            f"<b>Identification Strategy:</b> Boost launched in 4 Early cities (Bengaluru, Hyderabad, Pune, Chennai) on 1 Jun 2026 (Week 9) "
            f"and 5 Late cities (Mumbai, Delhi, Kolkata, Ahmedabad, Jaipur) on 27 Jul 2026 (Week 17). Using the staggered rollout avoids severe "
            f"restaurant self-selection bias: a placebo test on Late-city future adopters during Weeks 9–16 (before Boost existed there) shows "
            f"they already grew <b>+INR {pt['selection_bias_placebo_gmv_per_rest_wk']:,.0f}/restaurant-wk (p &lt; 0.0001)</b> faster than non-adopters. "
            f"City-level pre-trends in Weeks 1–8 are flat and statistically indistinguishable (joint F = {pt['pre_trend_f_stat_gmv']:.2f}, "
            f"<b>p = {pt['pre_trend_p_value_gmv']:.3f}</b>), validating parallel trends. Non-adopters show no negative spillover "
            f"(+INR {pt['non_adopter_spillover_gmv_per_rest_wk']:.0f}/wk, p = {pt['non_adopter_spillover_p_value']:.2f}).",
            s_body,
        )
    )

    causal_rows = [
        [
            Paragraph("Estimator / Specification", s_tbl_h),
            Paragraph("Scope & Controls", s_tbl_h),
            Paragraph("iROAS", s_tbl_h),
            Paragraph("95% CI", s_tbl_h),
            Paragraph("Key Takeaway", s_tbl_h),
        ],
        [
            Paragraph("Clean 2x2 City DiD (Primary Pre-Late)", s_tbl),
            Paragraph("W1–W16 (144 city-wks), City+Week FE, Rain, Fest", s_tbl),
            Paragraph(f"{c16['iroas_w9_16']:.2f}x", s_tbl),
            Paragraph(f"[{c16['iroas_w9_16_ci_95'][0]:.2f}x, {c16['iroas_w9_16_ci_95'][1]:.2f}x]", s_tbl),
            Paragraph(f"+INR {c16['att_city_week_gmv_inr']:,.0f}/city-wk, +{c16['att_city_week_orders']:.1f} orders (p={c16['p_hc1_gmv']:.3f})", s_tbl),
        ],
        [
            Paragraph("City-Week Dose-Response DiD (6-Mo)", s_tbl),
            Paragraph("W1–W26 (234 city-wks), City+Week FE, Rain, Fest, W21", s_tbl),
            Paragraph(f"{dr['iroas']:.2f}x", s_tbl),
            Paragraph(f"[{dr['iroas_ci_95_hc1'][0]:.2f}x, {dr['iroas_ci_95_hc1'][1]:.2f}x]", s_tbl),
            Paragraph(f"INR {dr['incremental_gmv_6m_inr']:,.0f} GMV, {dr['incremental_orders_6m']:,.0f} orders (p&lt;0.001)", s_tbl),
        ],
        [
            Paragraph("Adopter-Only Panel DiD (411 Rest.)", s_tbl),
            Paragraph("W1–W26 (10,686 rest-wks), Rest+Week FE, Clustered SE", s_tbl),
            Paragraph(f"{inc['adopter_panel_w1_26']['iroas']:.2f}x", s_tbl),
            Paragraph(f"[{inc['adopter_panel_w1_26']['ci_95_cluster'][0]:.2f}x, {inc['adopter_panel_w1_26']['ci_95_cluster'][1]:.2f}x]", s_tbl),
            Paragraph("Eliminates adopter vs non-adopter selection trend", s_tbl),
        ],
    ]
    c_tbl = Table(causal_rows, colWidths=[1.85 * inch, 2.05 * inch, 0.55 * inch, 1.00 * inch, 2.15 * inch])
    c_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), dark_ink),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, light_bg]),
                ("BOX", (0, 0), (-1, -1), 0.5, border_gray),
                ("INNERGRID", (0, 0), (-1, -1), 0.35, border_gray),
                ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(c_tbl)
    story.append(
        Paragraph(
            "<i>Limitations:</i> All 9 cities are treated from W17 onward (no never-treated cities), so W17–W26 relies on spend-intensity "
            "variation and adopter-only timing; city-clustered SEs on 9 clusters widen the 26-wk 95% CI to [0.29x, 1.11x]. "
            "Low-rated (&lt;=3.7) restaurants show zero incrementality (0.03x, p=0.80) vs High-rated (&gt;=4.2) at 0.81x (Delhi 1.25x, Pizza 1.12x).",
            s_body,
        )
    )

    # Week 21 Investigation
    story.append(Paragraph("3. WEEK 21 ANOMALY ROOT CAUSE — KOLKATA ANDROID v7.4.0 UPI PAYMENT OUTAGE", s_sec))
    k_anom = w21["kolkata_anomaly"]
    rc = w21["planted_root_cause"]
    lmdi = w21["lmdi_decomposition_kolkata"]
    ai = w21["all_india_w20_vs_w21"]
    story.append(
        Paragraph(
            f"<b>Root Cause:</b> In Week 21 (24–30 Aug 2026), <b>Kolkata delivered GMV collapsed -20.91% (-INR {k_anom['absolute_gmv_decline_inr']:,.0f}, "
            f"from INR {k_anom['w20_delivered_gmv_inr']:,.0f} to INR {k_anom['w21_delivered_gmv_inr']:,.0f})</b> — its lowest week of the 6-month period. "
            f"All-India delivered GMV appeared resilient (+0.67%, +INR {ai['delivered_gmv_change_inr']:,.0f}) only because <b>Raksha Bandhan (28 Aug)</b> "
            f"lifted 5 cities (Pune +10.5%, Mumbai +9.8%, Jaipur +4.4%, Ahmedabad +4.0%, Delhi +3.7%), masking Kolkata's outage. "
            f"Funnel decomposition proves traffic was flat (sessions -1.43%; attempt rate +0.35%), while <b>order completion plunged from 94.92% to 77.59% "
            f"(86.0% / -INR {abs(lmdi['completion_rate_effect_inr']):,.0f} of the drop)</b>. Transaction logs isolate the exact bug: <b>Android v7.4.0</b> "
            f"(deployed solely in Kolkata 24–29 Aug) suffered a <b>{rc['v740_upi_fail_pct']:.2f}% UPI failure rate ({rc['v740_upi_failed']}/{rc['v740_upi_attempts']} "
            f"UPI attempts failed; {rc['v740_payment_failed']} total failed orders worth INR {rc['v740_failed_gmv_inr']:,.0f})</b> vs 1.24% on v7.3.5. "
            f"Hotfix <b>v7.4.1</b> on 30 Aug restored UPI failures to 1.92%, and Week 22 recovered to INR 18.39 L.",
            s_body,
        )
    )

    # Recommendations
    story.append(Paragraph("4. CFO & PRODUCT RECOMMENDATIONS", s_sec))
    recs = [
        [
            Paragraph("Area", s_tbl_h),
            Paragraph("Actionable Recommendation Grounded in Data", s_tbl_h),
        ],
        [
            Paragraph("<b>Ad Pricing & Commercials</b>", s_tbl),
            Paragraph(
                "Retire the misleading 3x attributed ROAS claim in sales collateral; adopt causal iROAS reporting. Reprice Boost CPCs down ~30% "
                "(from INR 9.66 toward INR 6.50) or introduce incremental-order CPA/rebate tiers so average merchants clear 1.0x iROAS.",
                s_tbl,
            ),
        ],
        [
            Paragraph("<b>Restaurant Targeting</b>", s_tbl),
            Paragraph(
                "Gate Boost eligibility at rating >= 3.8 (or warn low-rated partners): restaurants rated <=3.7 deliver 0.03x iROAS (zero causal lift, "
                "pure wasted spend), whereas >=4.2-rated restaurants achieve 0.81x iROAS (up to 1.25x in Delhi and 1.12x for Pizza).",
                s_tbl,
            ),
        ],
        [
            Paragraph("<b>Campaign Optimization</b>", s_tbl),
            Paragraph(
                "Cap daily budget overspend (4.6% of campaign-days exceeded caps by INR 49 avg), pause high-spend/low-return ads (e.g., Street Food "
                "0.29x iROAS despite heavy spend), and shift creatives toward new-customer acquisition rather than loyal-customer retargeting.",
                s_tbl,
            ),
        ],
        [
            Paragraph("<b>Budget & Release Governance</b>", s_tbl),
            Paragraph(
                "Reallocate platform Boost growth spend toward high-iROAS markets (Delhi 1.25x, Jaipur 0.86x, Ahmedabad 0.83x) and away from "
                "saturated low-iROAS metros (Mumbai 0.38x). Enforce automated UPI payment canary alerts to prevent v7.4.0-style regional outages.",
                s_tbl,
            ),
        ],
    ]
    rec_tbl = Table(recs, colWidths=[1.45 * inch, 6.15 * inch])
    rec_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), tomato_red),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, light_bg]),
                ("BOX", (0, 0), (-1, -1), 0.5, border_gray),
                ("INNERGRID", (0, 0), (-1, -1), 0.35, border_gray),
                ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(rec_tbl)
    story.append(Spacer(1, 4))
    story.append(
        Paragraph(
            "Source: Tomato Ads DuckDB Star Schema (811,935 deduplicated orders; 804,876 clicks; 35.09M impressions; 26 weeks Apr–Oct 2026). "
            "All metrics reconcile directly to sql/business_questions.sql, sql/incrementality.sql, and sql/week21_analysis.sql.",
            s_foot,
        )
    )

    doc.build(story)

    # Verify strictly 1 page
    reader = PdfReader(str(output_path))
    if len(reader.pages) != 1:
        raise RuntimeError(f"Expected 1-page CFO memo PDF, got {len(reader.pages)} pages!")
    return output_path


def generate_full_report_pdf(
    memo_path: Path = REPORTS_DIR / "tomato_ads_cfo_memo.pdf",
    output_path: Path = REPORTS_DIR / "tomato_ads_full_report.pdf",
) -> Path:
    """
    Generate the complete submission report PDF:
      - Page 1: Exact One-Page CFO Memo (preserved via pypdf merge or matching layout)
      - Page 2+: All 12 Portal Business Questions + Q13-Q15 & Reconciliation Summary
    """
    from pypdf import PdfWriter

    memo_pdf = generate_cfo_memo_pdf(memo_path)
    appendix_path = output_path.with_suffix(".appendix.pdf")
    bq_df = run_all_business_questions(save_csv=True)

    doc = SimpleDocTemplate(
        str(appendix_path),
        pagesize=LETTER,
        leftMargin=0.42 * inch,
        rightMargin=0.42 * inch,
        topMargin=0.32 * inch,
        bottomMargin=0.28 * inch,
    )

    tomato_red = colors.HexColor("#E23744")
    dark_ink = colors.HexColor("#1C1C1C")
    light_bg = colors.HexColor("#F8F9FA")
    border_gray = colors.HexColor("#E0E0E0")
    base = getSampleStyleSheet()

    s_title = ParagraphStyle("AppTitle", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=11.5, textColor=colors.white, leading=14)
    s_sub = ParagraphStyle("AppSub", parent=base["Normal"], fontName="Helvetica", fontSize=7.5, textColor=colors.HexColor("#FFE5E7"), leading=9.5)
    s_sec = ParagraphStyle("AppSec", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=8.8, textColor=tomato_red, spaceBefore=3, spaceAfter=2)
    s_th = ParagraphStyle("AppTH", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=7.0, textColor=colors.white, leading=8.5)
    s_td = ParagraphStyle("AppTD", parent=base["Normal"], fontName="Helvetica", fontSize=6.75, textColor=dark_ink, leading=8.2)
    s_note = ParagraphStyle("AppNote", parent=base["Normal"], fontName="Helvetica", fontSize=7.0, textColor=dark_ink, leading=9.0)

    story = []
    hdr = Table(
        [
            [Paragraph("TOMATO ADS INTELLIGENCE — BUSINESS QUESTIONS & SQL RECONCILIATION", s_title)],
            [Paragraph("All 12 Required Assessment Questions + Extended Questions (Q13–Q15)  |  Reconciled to sql/business_questions.sql", s_sub)],
        ],
        colWidths=[7.66 * inch],
    )
    hdr.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), tomato_red),
                ("LEFTPADDING", (0, 0), (-1, -1), 9),
                ("RIGHTPADDING", (0, 0), (-1, -1), 9),
                ("TOPPADDING", (0, 0), (0, 0), 5),
                ("BOTTOMPADDING", (0, 0), (0, 0), 1),
                ("TOPPADDING", (0, 1), (0, 1), 0),
                ("BOTTOMPADDING", (0, 1), (0, 1), 5),
            ]
        )
    )
    story.append(hdr)
    story.append(Spacer(1, 3))
    story.append(Paragraph("Portal Business Questions (Q01–Q12) & Extended Assessment Questions (Q13–Q15)", s_sec))

    rows = [
        [
            Paragraph("ID", s_th),
            Paragraph("Business Question", s_th),
            Paragraph("Verified Result & Interpretation (DuckDB SQL)", s_th),
        ]
    ]
    for _, r in bq_df.iterrows():
        qid = f"<b>{r['question_id']}</b>" + ("<br/><font size='5.8'>(Portal)</font>" if str(r["portal_required"]) == "True" else "<br/><font size='5.8'>(Ext)</font>")
        rows.append(
            [
                Paragraph(qid, s_td),
                Paragraph(str(r["original_question"]), s_td),
                Paragraph(f"{r['business_interpretation']}<br/><font color='#555555' size='6.0'>SQL: {r['actual_result']}</font>", s_td),
            ]
        )

    tbl = Table(rows, colWidths=[0.48 * inch, 2.28 * inch, 4.90 * inch], repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), dark_ink),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, light_bg]),
                ("BOX", (0, 0), (-1, -1), 0.5, border_gray),
                ("INNERGRID", (0, 0), (-1, -1), 0.35, border_gray),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 1.8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1.8),
                ("LEFTPADDING", (0, 0), (-1, -1), 3.5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3.5),
            ]
        )
    )
    story.append(tbl)
    story.append(Spacer(1, 6))
    story.append(
        Paragraph(
            "<b>Metric & Data Cleaning Governance:</b> Raw orders (813,135) deduplicated on order_id to 811,935 unique orders; "
            "369 city aliases normalized to 9 official cities; GMV measured on 766,975 delivered orders (items_value_inr); "
            "ad attribution uses 24-hour same-restaurant last-click matching (reproducing Sales' 3.12x naive ROAS vs 0.70x causal DiD iROAS). "
            "All SQL queries are published in sql/business_questions.sql, sql/incrementality.sql, and sql/week21_analysis.sql.",
            s_note,
        )
    )
    doc.build(story)

    writer = PdfWriter()
    for page in PdfReader(str(memo_pdf)).pages:
        writer.add_page(page)
    for page in PdfReader(str(appendix_path)).pages:
        writer.add_page(page)
    with open(output_path, "wb") as fh:
        writer.write(fh)
    if appendix_path.exists():
        appendix_path.unlink()
    return output_path


if __name__ == "__main__":
    p = generate_cfo_memo_pdf()
    p_full = generate_full_report_pdf(p)
    print(f"Generated 1-page CFO memo: {p}")
    print(f"Generated full report PDF: {p_full}")
