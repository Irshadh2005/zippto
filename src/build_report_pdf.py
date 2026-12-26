"""Generate publication-grade PDF report (with standalone Page 1 CFO Memo).

Outputs:
  - reports/Zippto_Night_Owl_Report.pdf
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm, mm
from reportlab.platypus import (
    HRFlowable,
    Image,
    KeepTogether,
    PageBreak,
    Paragraph,
    Preformatted,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data" / "processed"
FIG_DIR = ROOT / "reports" / "figures"
OUT_PDF = ROOT / "reports" / "Zippto_Night_Owl_Report.pdf"

NAVY = colors.HexColor("#0F172A")
SLATE = colors.HexColor("#475569")
MUTED = colors.HexColor("#64748B")
INDIGO = colors.HexColor("#4F46E5")
TEAL = colors.HexColor("#0D9488")
EMERALD = colors.HexColor("#059669")
CORAL = colors.HexColor("#E11D48")
AMBER = colors.HexColor("#D97706")
BG_LIGHT = colors.HexColor("#F8FAFC")
BG_INDIGO = colors.HexColor("#EEF2FF")
BG_RED = colors.HexColor("#FFF1F2")
BG_GREEN = colors.HexColor("#ECFDF5")
BORDER = colors.HexColor("#CBD5E1")

PAGE_W, PAGE_H = A4
MARGIN = 1.45 * cm
CONTENT_W = PAGE_W - 2 * MARGIN


def draw_footer(canvas, doc):
    canvas.saveState()
    canvas.setStrokeColor(BORDER)
    canvas.setLineWidth(0.5)
    canvas.line(MARGIN, 1.05 * cm, PAGE_W - MARGIN, 1.05 * cm)
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(MUTED)
    canvas.drawString(MARGIN, 0.65 * cm, "Zippto Night Owl  |  Profitability, Experiment & Forecast Report  |  Data: Aug 3 – Nov 22, 2026 (IST)")
    canvas.drawRightString(PAGE_W - MARGIN, 0.65 * cm, f"Page {doc.page}")
    canvas.restoreState()


def build_styles():
    s = getSampleStyleSheet()
    return {
        "eyebrow": ParagraphStyle("eyebrow", fontName="Helvetica-Bold", fontSize=7.5, textColor=INDIGO, spaceAfter=2, leading=9),
        "title": ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=18, textColor=NAVY, spaceAfter=3, leading=21),
        "subtitle": ParagraphStyle("subtitle", fontName="Helvetica", fontSize=9.2, textColor=SLATE, spaceAfter=7, leading=12),
        "h1": ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=13, textColor=NAVY, spaceBefore=6, spaceAfter=4, leading=16),
        "h2": ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=9.2, textColor=INDIGO, spaceBefore=5, spaceAfter=2, leading=11),
        "body": ParagraphStyle("body", fontName="Helvetica", fontSize=7.9, textColor=NAVY, spaceAfter=3, leading=10.5),
        "body_sm": ParagraphStyle("body_sm", fontName="Helvetica", fontSize=7.2, textColor=SLATE, spaceAfter=2, leading=9.5),
        "bullet": ParagraphStyle("bullet", fontName="Helvetica", fontSize=7.7, textColor=NAVY, leftIndent=10, firstLineIndent=-6, spaceAfter=2, leading=10.0),
        "code": ParagraphStyle("code", fontName="Courier", fontSize=5.5, textColor=NAVY, leading=6.7, backColor=BG_LIGHT),
        "cell": ParagraphStyle("cell", fontName="Helvetica", fontSize=7.3, textColor=NAVY, leading=9.3),
        "cell_b": ParagraphStyle("cell_b", fontName="Helvetica-Bold", fontSize=7.3, textColor=NAVY, leading=9.3),
        "cell_hdr": ParagraphStyle("cell_hdr", fontName="Helvetica-Bold", fontSize=7.3, textColor=colors.white, leading=9.3),
        "caption": ParagraphStyle("caption", fontName="Helvetica-Oblique", fontSize=7.2, textColor=MUTED, spaceAfter=5, leading=9.2),
    }


def make_table(data, col_widths, st_styles, aligns=None, highlight_rows=None, header_bg=NAVY, font_size=7.3):
    tbl_data = []
    for r_idx, row in enumerate(data):
        out_r = []
        for c_idx, val in enumerate(row):
            al = TA_LEFT
            if aligns and c_idx < len(aligns):
                al = aligns[c_idx]
            if r_idx == 0:
                ps = ParagraphStyle("h", parent=st_styles["cell_hdr"], fontSize=font_size, alignment=al)
                out_r.append(Paragraph(str(val), ps))
            else:
                base = st_styles["cell_b"] if (highlight_rows and r_idx in highlight_rows) else st_styles["cell"]
                ps = ParagraphStyle("c", parent=base, fontSize=font_size, alignment=al)
                out_r.append(Paragraph(str(val), ps))
        tbl_data.append(out_r)

    t = Table(tbl_data, colWidths=col_widths, repeatRows=1)
    cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), header_bg),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2.7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.7),
        ("LEFTPADDING", (0, 0), (-1, -1), 4.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4.5),
        ("GRID", (0, 0), (-1, -1), 0.35, BORDER),
    ]
    for r in range(1, len(data)):
        if highlight_rows and r in highlight_rows:
            cmds.append(("BACKGROUND", (0, r), (-1, r), BG_INDIGO))
        elif r % 2 == 0:
            cmds.append(("BACKGROUND", (0, r), (-1, r), BG_LIGHT))
    t.setStyle(TableStyle(cmds))
    return t


def callout_box(html_text, bg, border_color, st_styles, pad=7):
    t = Table([[Paragraph(html_text, st_styles["body"])]], colWidths=[CONTENT_W])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), bg),
        ("LINEBEFORE", (0, 0), (0, -1), 3.5, border_color),
        ("BOX", (0, 0), (-1, -1), 0.3, BORDER),
        ("TOPPADDING", (0, 0), (-1, -1), pad),
        ("BOTTOMPADDING", (0, 0), (-1, -1), pad),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
    ]))
    return t


def kpi_strip(items, st_styles):
    w = CONTENT_W / len(items)
    row = []
    for label, val, sub, val_color in items:
        html = (
            f"<font size='6.6' color='#64748B'><b>{label.upper()}</b></font><br/>"
            f"<font size='12.5' color='{val_color}'><b>{val}</b></font><br/>"
            f"<font size='6.7' color='#475569'>{sub}</font>"
        )
        p = Paragraph(html, ParagraphStyle("kpi", fontName="Helvetica", leading=13, alignment=TA_CENTER))
        row.append(p)
    t = Table([row], colWidths=[w] * len(items))
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.white),
        ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, BORDER),
        ("TOPPADDING", (0, 0), (-1, -1), 4.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    return t


def fit_image(path: Path, max_w: float, max_h: float) -> Image:
    from PIL import Image as PILImage
    with PILImage.open(path) as im:
        pw, ph = im.size
    ratio = min(max_w / pw, max_h / ph)
    return Image(str(path), width=pw * ratio, height=ph * ratio)


def build_pdf():
    results = json.loads((DATA_DIR / "analysis_results.json").read_text())
    answers = pd.read_csv(DATA_DIR / "answers_12.csv")
    dq = results["dq"]
    ue = results["unit_economics"]
    exp = results["experiment"]
    halo = results["bonus_halo"]
    fcst = results["bonus_forecast"]

    st = build_styles()
    doc = SimpleDocTemplate(
        str(OUT_PDF),
        pagesize=A4,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=0.95 * cm,
        bottomMargin=1.25 * cm,
        title="Zippto Night Owl — Analytics Report & CFO Memo",
        author="Data Analyst (Gen AI) Round 2 Submission",
    )

    story = []

    # ==========================================================================
    # PAGE 1: STANDALONE 1-PAGE CFO MEMO (M6)
    # ==========================================================================
    header_tbl = Table([[
        Paragraph(
            "<font size='7.2' color='#A5B4FC'><b>MEMORANDUM  ·  CONFIDENTIAL  ·  ZIPPTO FINANCE &amp; GROWTH</b></font><br/>"
            "<font size='16' color='#FFFFFF'><b>Night Owl: Keep &amp; Fix — Do Not Shut Down, End Free Delivery</b></font><br/>"
            "<font size='8.2' color='#CBD5E1'>To: CFO &amp; VP Growth  |  From: Analytics  |  Period: Sep 28 – Nov 22, 2026 (Weeks 9–16, 173,726 delivered orders)</font>",
            ParagraphStyle("hdr", fontName="Helvetica", leading=16.5),
        )
    ]], colWidths=[CONTENT_W])
    header_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), NAVY),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (-1, -1), 13),
        ("RIGHTPADDING", (0, 0), (-1, -1), 13),
    ]))
    story.append(header_tbl)
    story.append(Spacer(1, 0.25 * cm))

    story.append(kpi_strip([
        ("Night CM / Order", "-Rs 21.52", "vs +Rs 97.17 Day", "#E11D48"),
        ("8-Wk Night Loss", "-Rs 6.32 L", "Annualized: -Rs 41.0 L", "#E11D48"),
        ("FD Lift: W9 → W16", "+36.6% → 0.0%", "Novelty p = 0.0022", "#D97706"),
        ("BLR+MUM @ Rs 25 Fee", "+Rs 0.69 L", "CM/ord: +Rs 3.90 / 8 wks", "#059669"),
    ], st))
    story.append(Spacer(1, 0.25 * cm))

    story.append(callout_box(
        "<b>THE DECISION: Keep &amp; Fix (Overall Post-Launch Recommendation).</b> Pause Night Owl in <b>Gurugram</b> and <b>Hyderabad</b>, keep it live in "
        "<b>Bengaluru</b> and <b>Mumbai</b>, and <b>immediately end the Rs 25 free-delivery waiver</b>. "
        "Assuming paused cities' fixed night-shift costs are fully avoidable, the RCT counterfactual flips 8-week night CM from "
        "<b>-Rs 6.32 lakh (observed) to +Rs 0.69 lakh (simulated; +Rs 7.01L swing)</b>. "
        "Inside that total, <b>Bengaluru drives the profit (+Rs 75,430)</b> while <b>Mumbai sits at breakeven (-Rs 6,086)</b> and warrants hub consolidation.",
        BG_INDIGO, INDIGO, st, pad=7,
    ))

    story.append(Paragraph("Three Pieces of Evidence", st["h2"]))

    ev_items = [
        ("1. The loss is a fixed-cost density problem, not a broken unit model.",
         "Before fixed store costs, night orders are <b>variable-contribution positive at +Rs 48.71/order</b> (Merch. Gross Profit + Delivery Fee Rs 113.71 &minus; Rider Rs 58.00 &minus; Pkg Rs 7.00). "
         "Fixed store staffing (<b>Rs 2,300/store-night &times; 896 store-nights = Rs 20.61L</b>, 0 zero-order) drives the -Rs 21.52/order loss. "
         "<b>Bengaluru</b> (45.0 ord/sn, <b>-Rs 1.77/ord</b> obs.; <b>+Rs 75,430</b> at Rs 25 fee) and <b>Mumbai</b> (40.1 ord/sn, <b>-Rs 9.41/ord</b> obs.; <b>-Rs 6,086</b> at Rs 25) are near breakeven (~37.1 at Rs 25). "
         "<b>Gurugram</b> (-Rs 50.65/ord) and <b>Hyderabad</b> (-Rs 52.14/ord) drive <b>83.8% of total night losses</b> (-Rs 5.29L of -Rs 6.32L)."),
        ("2. Free delivery burned margin for a novelty lift that evaporated to zero by Week 16.",
         "Randomization passed all checks (SRM p = 0.34, city balance p = 0.49, pre-launch orders p = 0.83). "
         "Pooled lift (+14.85%, p = 1.7e-10) is statistically significant but <b>economically unviable</b>: "
         "weekly lift decayed from <b>+36.57% (W9, Holm p = 4.5e-16)</b> to <b>+7.47% (W15, Holm p = 0.124)</b> and <b>-0.03% (W16, Holm p = 0.994)</b> "
         "(slope: -4.26 pp/wk, R&sup2; = 0.81, p = 0.0022). Conversion was flat (+0.35 pp, p = 0.38), AOV was flat (+Rs 0.99, clustered p = 0.71), "
         "and <b>night variable CM/user fell -Rs 12.48 (-31.0%, p = 5.5e-48)</b> (total N+D: <b>-Rs 7.47/user, p = 0.020</b>)."),
        ("3. Growth's daytime &lsquo;habit/halo&rsquo; thesis is not supported by the data.",
         "Although night repeat rate is high (<b>85.72%</b> placed 2+ orders), night orders did not spill over into incremental daytime demand. "
         "In the RCT, free-delivery users placed only <b>+0.0326 more day orders/user (+0.95%, p = 0.275)</b> post-launch (DiD p = 0.125). "
         "Observational DiD comparing night users to day-only users was slightly negative (-0.053 ord/user, p = 0.089). "
         "Forecasts confirm no organic rescue ahead: Weeks 17–20 are projected at <b>14,002 orders (-Rs 3.49L burn if unchanged)</b>."),
    ]
    for title_e, body_e in ev_items:
        story.append(Paragraph(f"<b>{title_e}</b> {body_e}", st["bullet"]))

    story.append(Spacer(1, 0.12 * cm))
    story.append(Paragraph("8-Week Turnaround Scenarios (Observed vs. Simulated Counterfactuals)", st["h2"]))
    scen_rows = [["Scenario", "Basis", "8W Orders", "Var. CM", "Fixed Store", "8W CM (Rs)", "CM/Ord"]]
    for sc in ue["scenarios"]:
        scen_rows.append([
            sc["scenario"],
            sc.get("basis", "Simulated"),
            f"{sc['est_8w_orders']:,.0f}",
            f"{sc['est_8w_var_cm']:,.0f}",
            f"{sc['est_8w_fixed_store_cost']:,.0f}",
            f"{sc['est_8w_cm']:+,.0f}",
            f"Rs {sc['est_cm_per_order']:+.2f}",
        ])
    story.append(make_table(
        scen_rows,
        [5.35*cm, 2.65*cm, 1.8*cm, 2.05*cm, 2.15*cm, 2.1*cm, 1.9*cm],
        st,
        aligns=[TA_LEFT, TA_CENTER, TA_RIGHT, TA_RIGHT, TA_RIGHT, TA_RIGHT, TA_RIGHT],
        highlight_rows={4},
        font_size=6.8,
    ))
    story.append(Paragraph(
        "Highlighted row = recommended Day-1 plan (simulated — NOT guaranteed savings). Assumes paused cities' fixed night-shift costs are fully avoidable. "
        "Sunset NIGHT15 &amp; 3-store consolidation rows assume flat demand (upper-bound sensitivity).",
        st["caption"],
    ))

    story.append(Paragraph("Key Risks &amp; Mitigations", st["h2"]))
    risk_rows = [
        ["Risk", "Why It Matters", "Mitigation / Action"],
        ["Long-run fee-shock churn", "Ending free delivery immediately could push marginal W16 users off the platform beyond the RCT window.", "A/B monitor BLR+MUM for 4 weeks after fee restoration; keep Rs 25 fee unless retention drops &gt;5%."],
        ["Refund margin exposure", "Night refund rate is 2.72% vs 1.81% day (50% higher). Under 22% margin loss, CM/ord worsens by Rs 2.84.", "Audit night item-quality/picking errors in dark stores before scaling further; track linked order_id refunds."],
        ["Seasonal / competitive blind spot", "Only 8 post-launch weeks (Oct–Nov, no holiday/monsoon baseline); rival 10-min apps may subsidize nights.", "Re-evaluate Gurugram/Hyderabad via 2-hub dark-store consolidation rather than permanent exit."],
        ["NIGHT15 / SLA trade-offs", "Night on-time (80.3%) looks better than day (66.6%) only because night SLA is 15 min vs 10 min day.", "Disclose 15-min promise explicitly; test NIGHT15 removal as a holdout before sunsetting."],
    ]
    story.append(make_table(risk_rows, [3.5*cm, 7.2*cm, 7.3*cm], st, font_size=6.9))

    story.append(Spacer(1, 0.14 * cm))
    story.append(Paragraph("Immediate 30-Day Execution Plan", st["h2"]))
    story.append(Paragraph(
        "<b>Week 1:</b> Sunset free-delivery waiver (restore Rs 25 fee across all night orders); issue 2-week pause notice for Gurugram &amp; Hyderabad night shifts. &nbsp;"
        "<b>Week 2–3:</b> Run 4-week holdout test on sunsetting <font name='Courier'>NIGHT15</font> in BLR+MUM (+Rs 1.50L upside/8w). &nbsp;"
        "<b>Week 4:</b> Pilot 3-store hub consolidation in Mumbai &amp; Bengaluru during 01:00–04:00 IST (+Rs 1.07L incremental upside/8w) while auditing night refund root causes.",
        st["body"],
    ))

    # ==========================================================================
    # PAGE 2: DATA QUALITY AUDIT (M1)
    # ==========================================================================
    story.append(PageBreak())
    story.append(Paragraph("SECTION 1  ·  MANDATORY REQUIREMENT M1", st["eyebrow"]))
    story.append(Paragraph("Data Quality Audit &amp; Cleaning Pipeline", st["h1"]))
    story.append(Paragraph(
        "Raw <font name='Courier'>orders.csv</font> contains <b>340,249 rows</b> spanning 16 weeks (Aug 3 – Nov 22, 2026 IST). "
        "Naive preprocessing fails catastrophically on this dataset due to cross-system duplicates, mixed timezones around midnight, "
        "and a deterministic +6-hour refund timestamp lag. Below is every issue found, rows affected, exact fix, and before/after counts.",
        st["body"],
    ))

    dq_tbl = [
        ["Issue", "Raw Count / Scope", "Fix Applied", "Analytical Impact If Missed"],
        ["Mixed UTC &amp; IST timestamps", f"{dq['raw_utc_rows']:,} raw rows (100% <font name='Courier'>legacy_pos</font>, all end in 'Z')", "Converted UTC &rarr; Asia/Kolkata (+05:30). 0 parse failures.", f"<b>{dq['utc_flip_total_night_day']:,} rows</b> flip night/day ({dq['utc_flip_night_to_day']:,} N&rarr;D, {dq['utc_flip_day_to_night']:,} D&rarr;N); {dq['utc_flip_cross_launch']:,} cross Sept 28 launch."],
        ["Inconsistent city spellings", f"{dq['rows_with_non_canonical_city']:,} rows (13 raw spellings)", "Mapped to 4 canonical names (Bengaluru, Mumbai, Gurugram, Hyderabad). 0 mismatches vs stores/riders/customers.", "Splits GMV, margins &amp; store joins across duplicate city buckets (e.g., Bombay vs mumbai vs Mumbai)."],
        ["Duplicate <font name='Courier'>order_id</font> rows", f"{dq['duplicate_order_id_rows_removed']:,} duplicate rows (3,702 pairs)", "Normalized city &amp; IST <i>first</i>, then deduplicated on <font name='Courier'>order_id</font> (preferring <font name='Courier'>app</font>). 0 core-field diffs.", f"Naive exact <font name='Courier'>drop_duplicates()</font> catches only <b>{dq['exact_raw_duplicates']:,}</b> — missing <b>{dq['duplicate_missed_by_naive_exact_dedup']:,}</b> (69%) hidden across city/TZ!"],
        ["Test / QA orders (non-overlapping)", f"{dq['test_rows_removed_after_dedup']:,} post-dedup ({dq['test_rows_raw']:,} raw; Rs 1 GMV)", "Removed <font name='Courier'>is_test=True</font> (100% match to <font name='Courier'>C_TEST_QA</font>). 17 overlap w/ dups — NOT double-counted.", "Artificially depresses AOV and inflates delivered/cancelled order counts."],
        ["Refund rows (-R, negative GMV)", f"{dq['clean_refunded_rows']:,} unique rows (all exactly +360 min lag)", "Stripped <font name='Courier'>-R</font> suffix and left-joined onto base DELIVERED <font name='Courier'>order_id</font>. 0 orphans, 0 double-refunds.", f"<b>{dq['refund_cross_night_day_boundary']:,} refunds</b> cross day/night ({dq['refund_day_to_night']:,} D&rarr;N); naive timestamp inflates night refund rate from <b>2.72% &rarr; 3.71%</b>!"],
        ["Cancelled orders", f"{dq['clean_cancelled_rows']:,} unique rows (no delivery time)", "Excluded from delivered KPIs &amp; unit economics.", "Overstates completed order volume and breaks SLA / margin denominators."],
    ]
    story.append(make_table(dq_tbl, [3.1*cm, 3.85*cm, 5.45*cm, 5.6*cm], st, font_size=7.0))
    story.append(Spacer(1, 0.25 * cm))
    story.append(fit_image(FIG_DIR / "07_dq_funnel_and_refund_trap.png", CONTENT_W, 5.8 * cm))
    story.append(Paragraph(
        "Figure 1: Left — cleaning funnel from 340,249 raw rows to 316,981 unique delivered orders. "
        "Right — linking refunds to base order_id removes the +1.0 pp distortion caused by the deterministic +6-hour refund timestamp lag.",
        st["caption"],
    ))

    story.append(Paragraph("Before / After Reconciliation &amp; City Consolidation", st["h2"]))
    rec_rows = [
        ["Pipeline Stage", "Rows", "Delta", "Status Breakdown / Note"],
        ["Raw orders.csv", f"{dq['raw_total_rows']:,}", "—", "321,328 DELIVERED · 10,128 REFUNDED · 8,793 CANCELLED"],
        ["After normalizing city &amp; IST, dedup on order_id", f"{dq['after_dedup_rows']:,}", f"-{dq['duplicate_order_id_rows_removed']:,}", "3,477 DELIVERED · 123 REFUNDED · 102 CANCELLED removed (17 also is_test)"],
        ["After removing test orders (is_test=True)", f"{dq['after_test_removal_rows']:,}", f"-{dq['test_rows_removed_after_dedup']:,}", "870 DELIVERED · 30 CANCELLED removed (all Rs 1 GMV, C_TEST_QA)"],
        ["Clean DELIVERED (analysis base)", f"{dq['clean_delivered_rows']:,}", "—", "Aug 3 06:00 – Nov 22 23:59 IST · 100% joined to stores, riders, customers &amp; exp"],
    ]
    story.append(make_table(rec_rows, [6.2*cm, 2.2*cm, 1.9*cm, 7.7*cm], st, aligns=[TA_LEFT, TA_RIGHT, TA_RIGHT, TA_LEFT], highlight_rows={4}, font_size=7.0))

    story.append(Spacer(1, 0.2 * cm))
    city_map_rows = [
        ["Canonical City", "Raw Spellings Consolidated", "Total Raw Rows", "Store / Rider / Customer Match"],
        ["Bengaluru", "Bengaluru (80,300), bengaluru (11,624), Bangalore (11,578), BLR (11,501)", "115,003", "100% (0 mismatches)"],
        ["Mumbai", "Mumbai (72,839), Bombay (15,687), mumbai (15,577)", "104,103", "100% (0 mismatches)"],
        ["Gurugram", "Gurugram (42,640), Gurgaon (9,228), gurugram (9,088)", "60,956", "100% (0 mismatches)"],
        ["Hyderabad", "Hyderabad (42,111), hyderabad (9,041), Hyd (9,035)", "60,187", "100% (0 mismatches)"],
    ]
    story.append(make_table(city_map_rows, [2.7*cm, 9.5*cm, 2.4*cm, 3.4*cm], st, aligns=[TA_LEFT, TA_LEFT, TA_RIGHT, TA_CENTER], font_size=7.0))

    story.append(Spacer(1, 0.15 * cm))
    story.append(Paragraph(
        "<b>Additional Integrity Checks Verified:</b> Zero missing values in core numeric/key columns (only <font name='Courier'>promo_code</font> is null when no promo used, and <font name='Courier'>delivered_minutes</font> is null only for CANCELLED/REFUNDED). "
        "Zero delivered orders with GMV &le; 0, discount &gt; GMV, or invalid delivery times. "
        f"<b>Hour-band partition &amp; Early Morning (04–06 IST) check:</b> <b>{dq.get('early_morning_04_06_delivered_orders', 0)}</b> delivered orders in 04:00–05:59 IST "
        f"(all <b>{dq.get('early_morning_04_06_refund_rows_lagged', 899)}</b> clean rows in 04–05 are +6h-lagged <font name='Courier'>REFUNDED</font> rows); "
        "100% of 316,981 delivered orders map cleanly into 5 active bands (0 nulls). "
        "All <b>896 expected store-nights</b> (16 night-enabled stores &times; 56 nights) recorded at least 10 orders (0 zero-order store-nights). "
        "Max timestamp <font name='Courier'>2026-11-23 05:03:47 IST</font> consists solely of +6h-lagged refund rows for Nov 22 evening orders.",
        st["body_sm"],
    ))

    # ==========================================================================
    # PAGE 3: UNIT ECONOMICS (M2)
    # ==========================================================================
    story.append(PageBreak())
    story.append(Paragraph("SECTION 2  ·  MANDATORY REQUIREMENT M2", st["eyebrow"]))
    story.append(Paragraph("Unit Economics: Where Night Orders Make or Lose Money", st["h1"]))
    story.append(Paragraph(
        "Per <font name='Courier'>cost_sheet.json</font>: <b>Merchandise Gross Profit = 22% &times; (GMV &minus; Discounts)</b>; "
        "<b>Variable Contribution = Merch. Gross Profit + Delivery Fee Revenue &minus; Rider Cost</b> (Rs 58 00–04, Rs 42 22–24, Rs 34 06–22 IST) <b>&minus; Packaging (Rs 7/order)</b>. "
        "<b>Fully Loaded CM = Variable Contribution &minus; Fixed Night Store Costs</b> (Rs 2,300/store-night summed directly from <font name='Courier'>store_nights</font>: 896 sn = <b>Rs 20,60,800</b>, incl. zero-order store-nights). "
        "<i>(Note: GMV is gross basket value, not net revenue.)</i> Post-launch: Weeks 9–16 (Sep 28 – Nov 22, 2026 IST).",
        st["body"],
    ))

    story.append(fit_image(FIG_DIR / "01_unit_economics_build.png", CONTENT_W, 4.55 * cm))
    story.append(Paragraph(
        "Figure 2: Margin build-up per delivered order (post-launch). Night orders earn +Rs 48.71/order before fixed store costs, "
        "but fixed store staffing of Rs 70.23/order pushes loaded CM to -Rs 21.52/order (vs +Rs 97.17 day).",
        st["caption"],
    ))

    story.append(fit_image(FIG_DIR / "02_city_night_economics.png", CONTENT_W, 4.15 * cm))
    story.append(Paragraph(
        "Figure 3: Night CM/order by city (left) and orders per store-night vs breakeven volume (right). "
        "At Rs 25 fee (control economics), breakeven drops from 47.2 to 37.1 orders/store-night: <b>Bengaluru reaches +Rs 75,430 (+Rs 7.90/ord)</b> while <b>Mumbai sits near breakeven at -Rs 6,086 (-Rs 0.74/ord)</b>.",
        st["caption"],
    ))

    story.append(Paragraph("Contribution Margin by Hour Band (Post-Launch, Weeks 9–16)", st["h2"]))
    hb_rows = [["Hour Band (IST)", "Orders", "AOV (Rs)", "Disc.", "Fee", "Net Rev", "Rider", "Pkg", "Store", "CM / Ord", "Ref. %"]]
    for r in ue["by_hour_band"]:
        hb_rows.append([
            r["hour_band"], f"{r['orders']:,}", f"{r['gmv_per_order']:.2f}", f"{r['discount_per_order']:.2f}",
            f"{r['delivery_fee_per_order']:.2f}", f"{r['net_rev_per_order']:.2f}", f"{r['rider_cost_per_order']:.2f}",
            f"{r['packaging_cost_per_order']:.2f}", f"{r['store_cost_per_order']:.2f}", f"<b>{r['cm_per_order']:+.2f}</b>",
            f"{r['refund_rate_pct']:.2f}%",
        ])
    story.append(make_table(
        hb_rows,
        [3.1*cm, 1.55*cm, 1.55*cm, 1.25*cm, 1.15*cm, 1.55*cm, 1.35*cm, 1.1*cm, 1.35*cm, 1.7*cm, 1.35*cm],
        st,
        aligns=[TA_LEFT] + [TA_RIGHT]*10,
        highlight_rows={1},
        font_size=6.8,
    ))

    story.append(Spacer(1, 0.2 * cm))
    story.append(Paragraph("Night Economics by City &amp; Fee Group (Sensitivity Included)", st["h2"]))
    cn_rows = [["City", "Orders", "Ord/SN", "BE Ord/SN", "Net Rev", "Var CM", "Store/Ord", "CM/Ord (Q7)", "CM w/ 22% Ref", "Total CM (Rs)"]]
    for r in sorted(ue["by_city_night"], key=lambda x: x["cm_per_order"]):
        cn_rows.append([
            r["city"], f"{r['orders']:,}", f"{r['orders_per_store_night']:.1f}", f"{r['breakeven_orders_per_sn']:.1f}",
            f"{r['net_rev_per_order']:.2f}", f"{r['var_cm_per_order']:.2f}", f"{r['store_cost_per_order']:.2f}",
            f"<b>{r['cm_per_order']:+.2f}</b>", f"{r['cm_adj_refund_22_per_order']:+.2f}", f"{r['total_cm']:+,.0f}",
        ])
    story.append(make_table(
        cn_rows,
        [2.2*cm, 1.45*cm, 1.3*cm, 1.65*cm, 1.55*cm, 1.45*cm, 1.65*cm, 2.0*cm, 2.25*cm, 2.5*cm],
        st,
        aligns=[TA_LEFT] + [TA_RIGHT]*9,
        highlight_rows={1},
        font_size=6.8,
    ))
    story.append(Paragraph(
        "<b>Note on Fee Arms:</b> Control orders (Rs 25 fee) earn <b>Var CM = +Rs 61.99/ord</b> (breakeven = <b>37.1 ord/store-night</b>); "
        "Free-delivery orders (Rs 0 fee) earn only <b>Var CM = +Rs 37.26/ord</b> (breakeven = <b>61.7 ord/store-night</b> — unattainable in any city!). "
        "<b>Note on Refunds:</b> Official Q6/Q7 formula follows <font name='Courier'>cost_sheet.json</font> verbatim; deducting 22% goods margin on refunded GMV lowers night CM/order by an extra Rs 2.84 (to -Rs 24.36/ord; Hyderabad -Rs 54.67/ord).",
        st["caption"],
    ))

    # Official Contribution-Margin Reconciliation Table (Overall + Day + All 4 Cities)
    cmr = results.get("cm_reconciliation", [])
    if cmr:
        story.append(Spacer(1, 0.14 * cm))
        story.append(Paragraph("Contribution-Margin Reconciliation (Python vs. store_nights vs. SQL Q6/Q7)", st["h2"]))
        cmr_rows = [["Scope", "Orders", "SN", "0-Ord SN", "Variable CM (Rs)", "Fixed Cost (Rs)", "Loaded CM (Rs)", "Py CM/Ord", "SQL", "Status"]]
        for r in cmr:
            cmr_rows.append([
                r["scope"], f"{r['delivered_orders']:,}", f"{r['store_nights']:,}", f"{r['zero_order_store_nights']}",
                f"{r['variable_contribution_total']:,.2f}", f"{r['fixed_night_store_cost_total']:,.2f}",
                f"<b>{r['fully_loaded_cm_total']:+,.2f}</b>", f"{r['fully_loaded_cm_per_order']:+.2f}",
                f"{r['sql_cm_per_order']:+.2f}", r["status"],
            ])
        story.append(make_table(
            cmr_rows,
            [3.2*cm, 1.35*cm, 0.9*cm, 1.25*cm, 2.35*cm, 2.25*cm, 2.4*cm, 1.65*cm, 1.45*cm, 1.2*cm],
            st,
            aligns=[TA_LEFT, TA_RIGHT, TA_RIGHT, TA_CENTER, TA_RIGHT, TA_RIGHT, TA_RIGHT, TA_RIGHT, TA_RIGHT, TA_CENTER],
            highlight_rows={1},
            font_size=6.3,
        ))

    # ==========================================================================
    # PAGE 4: THE 12 BUSINESS QUESTIONS (M3)
    # ==========================================================================
    story.append(PageBreak())
    story.append(Paragraph("SECTION 3  ·  MANDATORY REQUIREMENT M3", st["eyebrow"]))
    story.append(Paragraph("The 12 Business Questions — Official Answer Table", st["h1"]))
    story.append(Paragraph(
        "All 12 answers were produced by standard SQL queries in <font name='Courier'>sql/12_questions.sql</font> executed against SQLite "
        "(<font name='Courier'>zippto.db</font>) and cross-checked 100% identically against pandas. "
        "Night = 00:00–03:59:59 IST; Since launch = &ge; 2026-09-28 00:00 IST; Cleaned delivered orders only; Refunds linked by base <font name='Courier'>order_id</font>.",
        st["body"],
    ))

    q_rows = [["ID", "Business Question", "Verified Answer"]]
    for _, r in answers.iterrows():
        q_rows.append([r["id"], r["question"], f"<b>{r['answer']}</b>"])
    story.append(make_table(q_rows, [1.1*cm, 7.6*cm, 9.3*cm], st, aligns=[TA_CENTER, TA_LEFT, TA_LEFT], font_size=7.0))

    story.append(Spacer(1, 0.25 * cm))
    story.append(Paragraph("Hourly Contribution Margin Profile (All 22 Active Hours, Weeks 9–16)", st["h2"]))
    story.append(fit_image(FIG_DIR / "03_hourly_cm.png", CONTENT_W, 5.9 * cm))
    story.append(Paragraph(
        "Figure 4: Only the 00:00–04:00 IST Night Owl window is margin-negative (coral). Late evening (22:00–24:00, amber) has a Rs 42 rider cost "
        "but remains strongly positive (+Rs 89/order) with no fixed night-store surcharge. No orders occur from 04:00–06:00 IST.",
        st["caption"],
    ))

    # ==========================================================================
    # PAGE 5: KEY SQL QUERIES (M3 BACKING)
    # ==========================================================================
    story.append(PageBreak())
    story.append(Paragraph("SECTION 3 (CONT.)  ·  SQL QUERIES (sql/12_questions.sql)", st["eyebrow"]))
    story.append(Paragraph("SQL Queries Producing All 12 Answers", st["h1"]))
    story.append(Paragraph(
        "Full formatted source lives in <font name='Courier'>sql/12_questions.sql</font>. Key queries reproduced below for walkthrough review:",
        st["body_sm"],
    ))
    for i in range(0, 12):
        r = answers.iloc[i]
        # Compact nicely so all 12 fit across ~1.5 pages cleanly
        q_block = [
            Paragraph(f"<b>{r['id']}:</b> {r['question']}", ParagraphStyle("ql", fontName="Helvetica-Bold", fontSize=7.2, textColor=INDIGO, spaceBefore=3.5, spaceAfter=1)),
            Preformatted(r["sql_query"].strip(), st["code"]),
        ]
        story.append(KeepTogether(q_block))

    # ==========================================================================
    # PAGE 6/7: EXPERIMENT READOUT (M4)
    # ==========================================================================
    story.append(PageBreak())
    story.append(Paragraph("SECTION 4  ·  MANDATORY REQUIREMENT M4", st["eyebrow"]))
    story.append(Paragraph("Experiment Readout: Free Delivery vs Control", st["h1"]))
    story.append(Paragraph(
        "50/50 user-level A/B test launched Sep 28, 2026 across <b>42,000 customers</b> "
        "(<b>21,098 free_delivery</b> [Rs 0 night fee] vs <b>20,902 control</b> [Rs 25 night fee]; daytime fee stayed Rs 15 for both). "
        "Primary causal inference uses <b>Intention-to-Treat (ITT)</b> on all 42,000 assigned users via Welch two-sample t-tests and two-proportion z-tests.",
        st["body"],
    ))

    story.append(fit_image(FIG_DIR / "04_experiment_novelty.png", CONTENT_W, 4.8 * cm))
    story.append(Paragraph(
        "Figure 5: Left — weekly night orders per assigned user. Right — free-delivery % lift with 95% CI showing dramatic novelty decay "
        "from +36.57% (W9) to -0.03% (W16). Control stayed stable (~0.079–0.084 ord/user/wk), proving the fade came entirely from treatment wearing off.",
        st["caption"],
    ))

    story.append(Paragraph("Randomization &amp; Pre-Launch A/A Balance Checks (Passed)", st["h2"]))
    rand = exp["randomization"]
    pb = rand["pre_launch_balance"]
    bal_rows = [
        ["Check", "Free Delivery", "Control", "Diff / Statistic", "p-value", "Status"],
        ["Sample Ratio Mismatch (50/50)", f"{rand['n_fd']:,}", f"{rand['n_ctrl']:,}", f"&chi;&sup2; = {rand['srm_chi2']:.3f}", f"{rand['srm_p']:.4f}", "PASS"],
        ["City distribution (4 cities)", "Balanced", "Balanced", f"&chi;&sup2; = {rand['city_chi2']:.3f}", f"{rand['city_p']:.4f}", "PASS"],
        ["Signup date (days since min)", f"{rand['signup_balance']['mean_fd']:.2f}", f"{rand['signup_balance']['mean_ctrl']:.2f}", f"{rand['signup_balance']['diff']:+.2f}", f"{rand['signup_balance']['p_value']:.4f}", "PASS"],
        ["Pre-launch orders/user (W1–W8)", f"{pb['pre_orders']['mean_fd']:.4f}", f"{pb['pre_orders']['mean_ctrl']:.4f}", f"{pb['pre_orders']['diff']:+.4f}", f"{pb['pre_orders']['p_value']:.4f}", "PASS"],
        ["Pre-launch GMV/user (W1–W8)", f"Rs {pb['pre_gmv']['mean_fd']:.2f}", f"Rs {pb['pre_gmv']['mean_ctrl']:.2f}", f"Rs {pb['pre_gmv']['diff']:+.2f}", f"{pb['pre_gmv']['p_value']:.4f}", "PASS"],
        ["NIGHT15 promo usage share", f"{exp['promo_share_pct']['free_delivery']['NIGHT15']:.2f}%", f"{exp['promo_share_pct']['control']['NIGHT15']:.2f}%", "-0.24 pp", "—", "Balanced"],
    ]
    story.append(make_table(bal_rows, [4.8*cm, 2.5*cm, 2.5*cm, 2.8*cm, 2.2*cm, 3.2*cm], st, aligns=[TA_LEFT, TA_RIGHT, TA_RIGHT, TA_RIGHT, TA_RIGHT, TA_CENTER], font_size=6.9))

    story.append(Spacer(1, 0.16 * cm))
    story.append(Paragraph("Treatment Effects Scorecard (8 Weeks Pooled, 95% CIs)", st["h2"]))
    itt = exp["itt"]
    ol = exp["order_level"]
    cond = exp["conditional"]
    def _er(label, scope, d):
        if "diff_pp" in d:
            return [label, scope, f"{d['p_fd']*100:.2f}%", f"{d['p_ctrl']*100:.2f}%", f"{d['diff_pp']:+.2f} pp", f"[{d['ci_low_pp']:+.2f}, {d['ci_high_pp']:+.2f}]", f"{d['p_value']:.4g}"]
        return [label, scope, f"{d['mean_fd']:.4f}", f"{d['mean_ctrl']:.4f}", f"{d['diff']:+.4f} ({d['lift_pct']:+.2f}%)", f"[{d['ci_low']:+.4f}, {d['ci_high']:+.4f}]", f"{d['p_value']:.4g}"]

    eff_rows = [
        ["Metric", "Scope", "Free Del.", "Control", "Effect (Lift)", "95% CI", "p-value"],
        _er("Night conversion (%)", "ITT (42k)", itt["night_conversion"]),
        _er("Night orders / user (Q12)", "ITT (42k)", itt["night_orders_per_user"]),
        _er("Night repeat (&ge;2) of all", "ITT (42k)", itt["night_repeat_among_all"]),
        _er("Night GMV / user (Rs)", "ITT (42k)", itt["night_gmv_per_user"]),
        _er("Night Var. CM / user (Rs)", "ITT (42k)", itt["night_var_cm_per_user"]),
        _er("Day orders / user (halo)", "ITT (42k)", itt["day_orders_per_user"]),
        _er("Total (N+D) Var. CM / user", "ITT (42k)", itt["total_var_cm_per_user"]),
        _er("Freq. among converters", "Conditional*", cond["frequency_among_converters"]),
        _er("Night AOV / order (Rs)", "Order-lvl*", ol["aov_gmv"]),
        _er("Night Var. CM / order (Rs)", "Order-lvl*", ol["var_cm_per_order"]),
        _er("Night on-time rate", "Order-lvl*", ol["on_time_rate"]),
    ]
    story.append(make_table(eff_rows, [4.25*cm, 1.95*cm, 1.75*cm, 1.75*cm, 3.3*cm, 3.2*cm, 1.8*cm], st, aligns=[TA_LEFT, TA_CENTER, TA_RIGHT, TA_RIGHT, TA_RIGHT, TA_RIGHT, TA_RIGHT], highlight_rows={5, 7}, font_size=6.7))
    story.append(Paragraph(
        "*Conditional/order-level estimates use user-clustered delta-method SEs (virtually identical to unclustered: ratio ~1.00x) and may reflect selection into ordering. "
        "<b>Primary vs. Exploratory:</b> 8-week pooled ITT rows above are the <i>primary outcomes</i>; weekly comparisons below are <i>exploratory</i> novelty diagnostics adjusted with both Holm-Bonferroni (FWER) and Benjamini-Hochberg (FDR). "
        "<b>Statistical vs. Business Significance:</b> Pooled +14.85% lift is statistically significant (p=1.7e-10) but economically negative because it vanishes by W16 and burns Rs 12.48/user.",
        st["caption"],
    ))

    # Exploratory Weekly Multiple-Comparison Table (Holm-Bonferroni + BH-FDR + Bonferroni)
    story.append(Paragraph("Exploratory Weekly Comparisons (W9–W16: Multiple-Testing Adjusted)", st["h2"]))
    wk_rows = [["Week", "FD Ord", "Ctrl Ord", "Lift (%)", "95% CI %", "Raw p", "BH-adj q (FDR)", "Holm-adj p", "Bonf. p", "Sig. (Holm)"]]
    for w in exp["weekly"]:
        ci_lo_p = (w["ci_low"] / w["orders_per_user_ctrl"]) * 100.0
        ci_hi_p = (w["ci_high"] / w["orders_per_user_ctrl"]) * 100.0
        wk_rows.append([
            f"W{w['week']}", f"{w['orders_fd']:,}", f"{w['orders_ctrl']:,}",
            f"<b>{w['lift_pct']:+.2f}%</b>", f"[{ci_lo_p:+.1f}%, {ci_hi_p:+.1f}%]",
            f"{w['p_value']:.3g}", f"{w['p_value_bh']:.3g}", f"{w['p_value_holm']:.3g}",
            f"{w['p_value_bonf']:.3g}", "Yes" if w["sig_holm_05"] else "No",
        ])
    story.append(make_table(
        wk_rows,
        [1.1*cm, 1.35*cm, 1.4*cm, 1.5*cm, 2.55*cm, 1.75*cm, 2.25*cm, 2.0*cm, 1.8*cm, 2.3*cm],
        st,
        aligns=[TA_CENTER, TA_RIGHT, TA_RIGHT, TA_RIGHT, TA_CENTER, TA_RIGHT, TA_RIGHT, TA_RIGHT, TA_RIGHT, TA_CENTER],
        highlight_rows={7, 8},
        font_size=6.3,
    ))

    # ==========================================================================
    # PAGE 8: BONUS — HALO EFFECT & 4-WEEK DEMAND FORECAST
    # ==========================================================================
    story.append(PageBreak())
    story.append(Paragraph("SECTION 5  ·  BONUS ANALYSES (+30 PTS POOL)", st["eyebrow"]))
    story.append(Paragraph("Daytime Halo Analysis &amp; 4-Week Night Demand Forecast", st["h1"]))

    story.append(Paragraph("Bonus 1: Do Night Users Order More During the Day Too?", st["h2"]))
    story.append(Paragraph(
        "<b>Short answer: No statistically significant daytime habit/halo exists.</b> "
        "Comparing raw post-launch day orders between night users and day-only users is confounded by baseline engagement. "
        "Using both an <b>observational DiD</b> (post &minus; pre day orders: <b>-0.053 ord/user, p = 0.089</b>) and the <b>causal RCT</b> "
        "(free delivery vs control day orders: <b>+0.033 ord/user, +0.95%, p = 0.275</b>; DiD <b>+0.039, p = 0.125</b>), we cannot reject zero spillover.",
        st["body"],
    ))
    story.append(fit_image(FIG_DIR / "06_day_halo_rct.png", CONTENT_W, 5.2 * cm))
    story.append(Paragraph(
        "Figure 6: Weekly difference in day orders/user (Free Delivery minus Control) across W1–W8 (A/A pre-launch) and W9–W16 (post-launch) with 95% CIs.",
        st["caption"],
    ))

    story.append(Spacer(1, 0.15 * cm))
    story.append(Paragraph("Bonus 2: 4-Week Night Demand Forecast (Nov 23 – Dec 20, 2026)", st["h2"]))
    story.append(Paragraph(
        f"We trained a <b>Ridge regression with log(1+t) launch-decay trend and day-of-week seasonality</b> on 56 daily observations per city (W9–W16). "
        f"On the 14-day holdout (W15–W16, strictly causal split), MAPE was <b>{fcst['backtest']['ridge_log_trend_dow']['mape_pct']:.2f}%</b> "
        f"(vs MA-14: {fcst['backtest']['moving_avg_14d']['mape_pct']:.2f}%, DOW-Naive: {fcst['backtest']['dow_naive']['mape_pct']:.2f}%; MA-14 edges Ridge by 0.05 pp, Ridge kept for DOW seasonality &amp; launch-decay shape). "
        f"Projected total over Weeks 17–20: <b>{fcst['total_4w_orders']:,.0f} orders</b> (95% PI: [{fcst['total_4w_pi95_low']:,.0f}, {fcst['total_4w_pi95_high']:,.0f}]), "
        f"burning <b>-Rs {abs(fcst['total_4w_projected_cm_status_quo']):,.0f}</b> under status quo.",
        st["body"],
    ))
    story.append(fit_image(FIG_DIR / "05_demand_forecast.png", CONTENT_W, 5.7 * cm))
    story.append(Spacer(1, 0.15 * cm))

    fc_rows = [["City", "Hist Daily (W15–16)", "Fcst Daily (W17–20)", "4W Forecast Orders", "95% PI", "Ord / Store-Night", "Proj. 4W CM (Rs)"]]
    for c in fcst["by_city"]:
        fc_rows.append([
            c["city"], f"{c['hist_avg_daily']:.1f}", f"{c['fcst_avg_daily']:.1f}",
            f"{c['fcst_4w_orders']:,.0f}", f"[{c['fcst_4w_pi95_low']:,.0f}, {c['fcst_4w_pi95_high']:,.0f}]",
            f"{c['fcst_orders_per_store_night']:.1f}", f"{c['projected_4w_cm_inr']:+,.0f}",
        ])
    fc_rows.append([
        "<b>Total</b>", f"<b>{fcst['total_daily_avg_hist_last14']:.1f}</b>", f"<b>{fcst['total_daily_avg_fcst']:.1f}</b>",
        f"<b>{fcst['total_4w_orders']:,.0f}</b>", f"<b>[{fcst['total_4w_pi95_low']:,.0f}, {fcst['total_4w_pi95_high']:,.0f}]</b>",
        f"<b>{fcst['total_daily_avg_fcst']/16:.1f}</b>", f"<b>{fcst['total_4w_projected_cm_status_quo']:+,.0f}</b>",
    ])
    story.append(make_table(fc_rows, [2.3*cm, 2.5*cm, 2.5*cm, 2.5*cm, 3.2*cm, 2.3*cm, 2.7*cm], st, aligns=[TA_LEFT] + [TA_RIGHT]*6, highlight_rows={5}, font_size=7.0))

    # ==========================================================================
    # PAGE 9: M7 AI JUDGMENT & WALKTHROUGH NOTES
    # ==========================================================================
    story.append(PageBreak())
    story.append(Paragraph("SECTION 6  ·  MANDATORY REQUIREMENT M7", st["eyebrow"]))
    story.append(Paragraph("AI Judgment: Where AI Helped, How I Checked It, &amp; Where It Was Wrong", st["h1"]))

    ai_cards = [
        ("Where AI Accelerated the Work", BG_GREEN, EMERALD,
         "• <b>Schema audit &amp; edge-case enumeration:</b> Drafted multi-pass Python checks testing duplicates across raw vs normalized columns, UTC/IST boundary flips, refund lag distributions, and cross-table city integrity in minutes instead of hours.<br/>"
         "• <b>Pipeline &amp; SQL dual-implementation:</b> Generated reproducible Parquet + SQLite ETL (<font name='Courier'>src/pipeline.py</font>) and all 12 standard SQL queries (<font name='Courier'>sql/12_questions.sql</font>) in parallel.<br/>"
         "• <b>Statistical rigor &amp; UI polish:</b> Scaffolded Welch t-tests, two-proportion z-tests, SRM/A/A balance checks, weekly novelty regression, Ridge demand forecasting, ReportLab PDF layout, and the multi-tab Streamlit dashboard with an offline 'Ask the Data' chat."),
        ("How I Independently Verified Every Number", BG_INDIGO, INDIGO,
         "• <b>Hard assertions inside the pipeline:</b> Asserted 0 unmapped cities, 0 store/rider/customer city mismatches, 0 non-identical duplicates after normalization, 0 orphan/double refunds, and exact 100% agreement between <font name='Courier'>source_system == 'legacy_pos'</font> and trailing <font name='Courier'>'Z'</font>.<br/>"
         "• <b>SQL vs. pandas cross-checks:</b> 24/24 automated reconciliation checks + 6/6 CM reconciliation rows assert exact agreement between SQLite SQL and independent pandas calculations (plus <b>17 automated tests</b> in <font name='Courier'>tests/test_validation.py</font>, incl. synthetic zero-order store-night safety, Early Morning 04–06 partition, single-arm shared-fixed guard, and BH/Holm ordering).<br/>"
         "• <b>Sanity checks on experiment mechanics:</b> Confirmed control users always paid Rs 25 at night, free_delivery always paid Rs 0, day fee was Rs 15 for both, and <font name='Courier'>NIGHT15</font> usage was balanced (18.25% vs 18.01%).<br/>"
         "• <b>Reproducible code review:</b> Ran every script end-to-end from raw CSVs, standardized Q12 lift rounding to 14.85% (14.8550% exact) everywhere, and verified the live Streamlit UI via <font name='Courier'>AppTest</font>."),
        ("Specific Places AI Was Wrong (or Would Have Misled Me)", BG_RED, CORAL,
         "<b>1. Initial naive framing of daytime 'halo' &amp; pooled experiment lift:</b> "
         "Raw counts showed <i>free_delivery</i> had 1,359 more day orders (72,871 vs 71,512) than <i>control</i>, and AI initially flagged this as a likely &ldquo;major habit halo.&rdquo; "
         "Formal Welch t-testing across all 42,000 assigned users refuted that: <b>+0.0326 ord/user, p = 0.275 — indistinguishable from noise</b>! Similarly, pooled +14.85% lift masks complete collapse by W16 (-0.03%).<br/><br/>"
         "<b>2. SQLite query-plan trap &amp; Altair 6 runtime crash:</b> "
         "In Q12, SQLite chose <font name='Courier'>idx_oc_post_night</font> instead of <font name='Courier'>customer_id</font> (probing 42k &times; 29k &approx; 1.23 billion rows, ~14 min!). Pre-aggregating <font name='Courier'>night_orders_per_user</font> cut runtime to <b>under 2 seconds</b>! Also caught an Altair 6 nested <font name='Courier'>alt.condition()</font> runtime crash via <font name='Courier'>AppTest</font> and fixed a hardcoded 14.86% reference line.<br/><br/>"
         "<b>3. Row-level fixed-cost allocation &amp; single-arm guard:</b> "
         "Initial dashboard code summed row-level allocated fixed store costs instead of summing <font name='Courier'>store_nights</font> directly, and single-arm filtering allocated shared fixed costs to one arm. Fixed via <font name='Courier'>src/metrics.py</font> (exact pool sum; shared costs unallocated on single-arm views). Raw <font name='Courier'>df.duplicated()</font> caught only 1,133 vs 3,702 normalized duplicates; naive refund timestamps inflated night refund rate from 2.72% to 3.71%."),
    ]
    for title_c, bg_c, bd_c, body_c in ai_cards:
        story.append(Paragraph(title_c, st["h2"]))
        story.append(callout_box(body_c, bg_c, bd_c, st, pad=8))
        story.append(Spacer(1, 0.1 * cm))

    story.append(Spacer(1, 0.12 * cm))
    story.append(Paragraph("Walkthrough Quick-Reference (20-Minute Defense Prep)", st["h2"]))
    wt_rows = [
        ["Likely Walkthrough Question", "Crisp Answer"],
        ["Walk through one cleaning decision.", "Normalizing city (13→4) and UTC→IST (102,224 rows) <i>before</i> deduplicating on order_id. Exact raw dedup caught 1,133 rows; normalized dedup caught all 3,702 (2,569 hidden across city/TZ), with 0 remaining field mismatches."],
        ["How did you compute margin?", "Exact cost_sheet.json: 0.22*(GMV - discount) + fee - rider(hr) - 7(pkg) - night_store(2300/sn). Night var CM = +Rs 48.71/ord; fixed store = Rs 70.23/ord (896 sn × Rs 2,300 = Rs 20.61L, 0 zero-order sn) → loaded CM = -Rs 21.52/ord. Refund sensitivity (-22% margin) shown separately (-Rs 24.36/ord)."],
        ["Could the experiment result be wrong?", "Randomization is clean (SRM p=0.34, A/A p=0.83) and SUTVA rider congestion looks benign (on-time 80.36% vs 80.26%). Main risks: (a) 8-week horizon misses long-term habit, though W16 convergence to -0.03% argues against it; (b) abrupt fee hike after 8 weeks could trigger framing/loss-aversion churn beyond RCT control; (c) no competitor-pricing telemetry."],
    ]
    story.append(make_table(wt_rows, [4.6*cm, 13.4*cm], st, font_size=7.0))

    doc.build(story, onFirstPage=draw_footer, onLaterPages=draw_footer)
    print(f"PDF written: {OUT_PDF} ({OUT_PDF.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    build_pdf()
