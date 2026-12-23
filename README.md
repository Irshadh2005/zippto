# 🦉 Zippto Night Owl: Are Late-Night Orders Making or Losing Money?

**India AI Open · Round 2 · Data Analyst (Gen AI) — Build**

Zippto launched midnight-to-4 AM delivery across 4 cities (16 night-enabled dark stores) 8 weeks ago and ran a 50/50 free-delivery experiment on 42,000 users. **The CFO thinks nights burn cash. Growth says they build a habit. This repo settles it with data.**

---

## 🔗 Live Links
- **Live Interactive Dashboard (Streamlit):** _Add your deployed Streamlit Cloud URL here_
- **PDF Report (includes standalone 1-page CFO Memo on Page 1):** [`reports/Zippto_Night_Owl_Report.pdf`](reports/Zippto_Night_Owl_Report.pdf)
- **Standalone Markdown CFO Memo:** [`reports/CFO_MEMO.md`](reports/CFO_MEMO.md)
- **AI Judgment Notes (M7):** [`reports/AI_JUDGMENT.md`](reports/AI_JUDGMENT.md)
- **SQL Queries (all 12 questions):** [`sql/12_questions.sql`](sql/12_questions.sql)

---

## 🎯 Executive Verdict: **Keep & Fix**

- **Do NOT shut down Night Owl everywhere, and do NOT keep subsidizing free delivery.**
- Night orders lose **-₹21.52/order** overall (**-₹6.32L in 8 weeks**), vs **+₹97.17/order** during the day — **but variable contribution margin is POSITIVE (+₹48.71/order)** before fixed store costs (`₹2,300/store-night`).
- **Bengaluru (-₹1.77/order)** and **Mumbai (-₹9.41/order)** are near breakeven (~45 and ~40 orders/store-night vs ~37.1 breakeven at ₹25 fee). **Gurugram (-₹50.65)** and **Hyderabad (-₹52.14)** drive **83.8%** of total night losses.
- **Free delivery suffered severe novelty decay:** Lift collapsed from **+36.57% (Week 9)** to **-0.03% (Week 16, p = 0.994)** while destroying **-₹12.48/user** in night variable CM (**-31.0%, p = 5.5e-48**).
- **Recommended action:** Pause Gurugram & Hyderabad, keep Bengaluru & Mumbai, and end the ₹25 free-delivery waiver → flips 8-week night CM from **-₹6.32L to +₹0.69L (+₹3.90/order; +₹7.01L swing)**.

---

## 📋 The 12 Business Questions — Summary Table

Full SQL queries are in [`sql/12_questions.sql`](sql/12_questions.sql) and [`data/processed/answers_12.csv`](data/processed/answers_12.csv).

| ID | Question | Answer |
|---|---|---|
| Q01 | Delivered orders after cleaning (all 16 weeks) | **316,981** |
| Q02 | Net GMV (GMV − refunds) by city since launch, ranked | **#1 Bengaluru** ₹32,123,771.74 · **#2 Mumbai** ₹29,164,027.49 · **#3 Gurugram** ₹17,017,372.66 · **#4 Hyderabad** ₹16,815,852.52 |
| Q03 | Share of orders since launch that are night orders | **16.89%** (29,343 / 173,726) |
| Q04 | AOV (GMV) of night and day orders since launch | Night: **₹475.08** · Day: **₹575.30** |
| Q05 | On-time % (≤ promised mins) since launch | Night: **80.31%** (15 min SLA) · Day: **66.58%** (10 min SLA) |
| Q06 | Contribution margin per order since launch (incl. zero-order store-nights) | Night: **-₹21.52** · Day: **+₹97.17** |
| Q07 | City with most negative CM per night order | **Hyderabad** (-₹52.14/order; total -₹263,896.17) |
| Q08 | Night repeat rate (≥2 night orders since launch) | **85.72%** (7,687 / 8,968) |
| Q09 | Refund rate (refunded GMV / GMV) since launch | Night: **2.72%** · Day: **1.81%** *(linked by `order_id`, avoiding +6h lag trap)* |
| Q10 | Duplicate order rows removed | **3,702** *(exact raw dedup caught only 1,133; 2,569 hidden across city/UTC-IST)* |
| Q11 | Raw rows stamped in UTC | **102,224** (`legacy_pos`, all ending in `'Z'`) |
| Q12 | Night orders/assigned user (free_delivery vs control) & % lift | FD: **0.7467** · Control: **0.6501** · Lift: **+14.85%** *(W9 +36.6% → W16 -0.03%)* |

---

## 🧹 Data Quality Highlights (M1)
- **340,249 raw rows → 316,981 unique delivered orders** (8,661 cancelled; 10,005 unique refunds linked by base `order_id`).
- **102,224 UTC rows converted to IST** (`legacy_pos` trailing `'Z'`), preventing **17,710 night/day flips** and **201 launch-boundary shifts**.
- **13 raw city spellings → 4 canonical names** (0 mismatches vs stores, riders, and customers).
- **3,702 duplicate `order_id` rows removed** *after* normalizing city & IST (naive exact `drop_duplicates()` misses 2,569!).
- **900 unique test orders removed** post-dedup (917 raw; `is_test == True` ⇔ `C_TEST_QA`, all ₹1 GMV; 17 overlap with duplicates).
- **Refund +6h lag trap fixed:** All 10,005 `-R` refund rows lag their base order by exactly 360 min; 4,303 cross the day/night boundary. Linking by `order_id` corrects night refund rate from **3.71% → 2.72%**.

---

## 🚀 Quickstart (Run Locally)

```bash
pip install -r requirements.txt

# 1. Place extracted dataset CSVs in data/raw/extracted/ and run ETL:
python src/pipeline.py

# 2. Run SQL verification, unit economics, experiment stats, halo, forecast & charts:
python src/run_all_analyses.py

# 3. Rebuild PDF report (optional):
python src/build_report_pdf.py

# 4. Launch interactive dashboard:
streamlit run app.py
```

*Note: `data/processed/*.parquet`, `analysis_results.json`, `answers_12.csv`, and `forecast_4w.csv` are committed so `streamlit run app.py` works instantly on Streamlit Cloud without needing the raw archive or the >100 MB local SQLite binary.*

---

## 📁 Repository Structure
```text
├── app.py                              # Multi-tab Streamlit dashboard (M5 + Bonus Chat)
├── .streamlit/config.toml              # Dashboard theme
├── requirements.txt
├── sql/
│   └── 12_questions.sql                # All 12 verified SQL queries
├── src/
│   ├── 00_explore_raw.py               # Initial raw schema audit
│   ├── 01_deep_audit.py                # Deep duplicate / UTC / refund / boundary audit
│   ├── 02_check_boundaries_and_margin.py
│   ├── pipeline.py                     # Clean ETL -> Parquet + SQLite + dq_summary.json
│   ├── run_all_analyses.py             # SQL verification, M2, M4, Halo, Forecast & PNG charts
│   ├── chat_engine.py                  # Offline-ready 'Ask the Data' chat engine
│   └── build_report_pdf.py             # ReportLab 10-page PDF generator
├── notebooks/
│   └── zippto_night_owl_analysis.ipynb # Walk-through analysis notebook
├── data/processed/                     # Clean Parquets + JSON/CSV summaries (no raw/SQLite DB)
└── reports/
    ├── Zippto_Night_Owl_Report.pdf     # Full PDF report (Page 1 = 1-page CFO Memo)
    ├── CFO_MEMO.md                     # Standalone CFO memo (M6)
    ├── AI_JUDGMENT.md                  # AI judgment & verification notes (M7)
    └── figures/                        # High-DPI matplotlib figures
```
