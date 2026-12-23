# M7: AI Judgment — Where AI Helped, How I Verified It, and Where It Was Wrong

## 1. Where AI Helped Most
- **Rapid schema & edge-case auditing:** Drafted multi-pass Python checks (`src/00_explore_raw.py`, `src/01_deep_audit.py`) that tested raw vs. normalized duplicates, timezone boundary flips, refund timestamp lags, store/rider/customer city mismatches, and promo/fee distributions in minutes.
- **Dual-implementation verification:** Generated both the reproducible ETL pipeline (`src/pipeline.py`) and all 12 standard SQL queries (`sql/12_questions.sql`), making cross-checking effortless.
- **Statistical depth & presentation:** Accelerated Welch t-tests, two-proportion z-tests, SRM/A/A balance checks, weekly novelty regression, Ridge demand forecasting with 14-day backtest, ReportLab PDF generation, and the interactive Streamlit dashboard with an offline-ready "Ask the Data" chat.

## 2. How I Independently Verified AI Outputs
- **Hard pipeline assertions:** `src/pipeline.py` fails immediately if any unmapped city, store/rider/customer city mismatch, non-identical post-normalization duplicate, orphan/double refund, or mismatch between `source_system == 'legacy_pos'` and trailing `'Z'` appears.
- **SQLite vs. pandas cross-checks:** `src/run_all_analyses.py` asserts exact agreement between SQL results and independent pandas computations (e.g., Q01 = `316,981`, Q06 night CM = `-₹21.52/order`, Q12 FD orders/user = `0.7467`).
- **Experiment integrity checks:** Verified `control` orders always paid `₹25` at night, `free_delivery` always paid `₹0`, day orders always paid `₹15`, and `NIGHT15` promo share was balanced across arms (`18.25%` vs `18.01%`).
- **PDF & visual inspection:** Inspected rendered PDF page counts and character densities via `pypdf`, catching and fixing two spillover orphan pages (reducing 12 pages → 10 clean balanced pages so the CFO memo sits strictly on Page 1).

## 3. Specific Places AI Was Wrong (or Initially Misleading)
1. **Premature daytime "halo" hypothesis (analytical error caught by formal testing):**  
   After an early exploratory script showed `free_delivery` had **1,359 more day orders** (`72,871` vs `71,512`) than `control` while pre-launch totals looked equal, the AI's commentary eagerly called this a potential *"major halo effect that changes the entire CFO memo economics."* When I actually ran the formal user-level Welch t-test across all 42,000 assigned users, the effect was **+0.0326 ord/user (+0.95%), `p = 0.2752`** — completely indistinguishable from random noise! (Even Bengaluru's `+3.02%, p = 0.0457` fails Bonferroni correction across 4 cities, and Hyderabad went `-3.39%, p = 0.094`.)
2. **Unindexed SQLite join expression (`SUBSTR` CTE):**  
   AI wrote Q02 and Q09 in `sql/12_questions.sql` joining refunds via `SUBSTR(order_id, 1, LENGTH(order_id) - 2)` on a 335k-row table without a materialized `base_order_id` column/index, which made `run_all_analyses.py` take **14 minutes** instead of ~2 seconds. (Easily fixed for production by storing `base_order_id` as an indexed column; results are 100% identical.)
3. **Classic dataset traps that would fail a naive first pass:**
   - Running `orders.duplicated()` raw catches only **1,133** duplicates instead of **3,702** (missing **2,569** hidden across city spellings & `legacy_pos` UTC vs. `app` IST).
   - Filtering refund rows by their own `created_at` timestamp (ignoring the deterministic **+360-minute lag**) falsely inflates the night refund rate from **2.72% to 3.71%**.
   - Treating the pooled **+14.85%** experiment lift as permanent without checking weekly decay misses that lift fell from **+36.57% (W9)** to **-0.03% (W16)**.
   - Minor sandbox/UI fixes caught during review: PowerShell `Expand-Archive` failed in headless console (switched to Python `zipfile`), and an unused `st.columns(2)` line in `app.py` was removed.
