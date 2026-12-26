# M7: AI Judgment — Where AI Helped, How I Verified It, and Where It Was Wrong

## 1. Where AI Helped Most
- **Rapid schema & edge-case auditing:** Drafted multi-pass Python checks (`src/00_explore_raw.py`, `src/01_deep_audit.py`) testing raw vs. normalized duplicates, UTC/IST boundary flips, refund timestamp lags, cross-table city integrity, and promo/fee distributions in minutes.
- **Dual-implementation verification:** Generated both the reproducible ETL pipeline (`src/pipeline.py`) and all 12 standard SQL queries (`sql/12_questions.sql`), enabling strict cross-checking.
- **Statistical depth & interactive delivery:** Accelerated Welch t-tests, two-proportion z-tests, Holm-Bonferroni + Benjamini-Hochberg (FDR) multiple-comparison adjustments, user-clustered delta-method SEs, SRM/A/A balance checks, weekly novelty regression, Ridge forecasting with 14-day holdout backtest, ReportLab PDF layout, and the Streamlit dashboard with a grounded "Ask the Data" chat.

## 2. How I Independently Verified AI Outputs
- **Hard pipeline assertions:** `src/pipeline.py` asserts 0 unmapped cities, 0 store/rider/customer city mismatches, 0 non-identical post-normalization duplicates, 0 orphan/double refunds, and 100% agreement between `source_system == 'legacy_pos'` and trailing `'Z'`.
- **24-check SQL vs. Python reconciliation:** `src/run_all_analyses.py` verifies all 12 questions (city GMV ranks, shares, AOVs, SLAs, margins, repeat rate, refund rates, duplicate/UTC counts, and Q12 lift) match SQLite SQL within strict tolerances (`0.00` to `0.05` INR / `0.01` pp).
- **Automated validation suite (`tests/test_validation.py`):** 17 unit/integration tests covering duplicate prevention, test-order removal, city standardization, IST timestamps, refund linkage, zero-order store-night cost preservation (synthetic + real), SQL reconciliation, `Early Morning (04-06)` partition validation (`0` delivered, `899` lagged refund rows), city-level CM reconciliation, single-arm shared-fixed-cost guard, assigned-user ITT denominators, BH/Holm ordering, and forecast leakage checks.
- **Runtime UI testing (`streamlit.testing.v1.AppTest`):** Exercised initial load, chat button clicks, and filter transitions against the live Streamlit runtime.

## 3. Specific Places AI Was Wrong (or Initially Misleading)
1. **Premature daytime "halo" hypothesis:**  
   Early exploratory counts showed `free_delivery` had 1,359 more day orders (`72,871` vs `71,512`) than `control` while pre-launch totals looked balanced, prompting an eager initial comment about a "major habit halo." Formal user-level Welch t-testing across all 42,000 assigned users refuted that: **+0.0326 ord/user (+0.95%), `p = 0.2752`** (not significant; even Bengaluru's uncorrected `p = 0.0457` fails Bonferroni across 4 cities, and Hyderabad moved `-3.39%`).
2. **Row-level fixed-cost allocation & single-arm guard:**  
   The initial dashboard aggregated `orders_delivered.contribution_margin` (order-level allocated fixed store cost) instead of summing `store_nights.night_store_cost` directly, and single-arm filters allocated shared fixed costs to one arm. Fixed via `src/metrics.py` (exact pool sum; shared costs unallocated on single-arm views) + unit tests in `tests/test_validation.py`.
3. **Hardcoded dashboard hero verdict & rounding slip (`14.86%` vs `14.85%`):**  
   The initial Streamlit hero banner showed overall post-launch conclusions even when users filtered down to a single city or daypart, and one matplotlib reference line hardcoded `14.86%` while SQL/Python Q12 rounded `14.8550%` to `14.85%`. Both were caught during technical audit and replaced with dynamic values and a separate filtered-subset insight banner.
4. **SQLite query-plan trap in Q12 (1.23B row probes → seconds!):**  
   Initially, I assumed the ~14-minute runtime came from `SUBSTR()` in Q02/Q09. Running `EXPLAIN QUERY PLAN` revealed the real culprit was **Q12**: SQLite picked `idx_oc_post_night` instead of `customer_id` inside the `LEFT JOIN`, probing `42,000 × 29,343 ≈ 1.23 billion` rows! Pre-aggregating `night_orders_per_user` (plus indexing `base_order_id` for Q02/Q09) cut total execution to **seconds**.
5. **Altair 6 runtime bug caught by `AppTest`:**  
   Nested `alt.condition(..., alt.condition(...))` passed `py_compile` cleanly but raised `TypeError: _Conditional() got multiple values for keyword argument 'condition'` at runtime in Altair 6; replaced with a precomputed `bar_color` column (`scale=None`).
6. **Classic dataset traps avoided after inspection:**  
   Raw `df.duplicated()` catches only **1,133** duplicates vs. **3,702** post-normalization (missing **2,569** across city spellings/UTC-IST); filtering refunds by their own timestamp (+360 min lag) falsely inflates night refund rate from **2.72% → 3.71%**; taking pooled **+14.85%** lift at face value misses novelty decay to **-0.03%** in Week 16.
