"""Offline-first natural language 'Ask the Data' engine for Zippto Night Owl.

Matches analytical questions deterministically against verified metrics and live
filtered DataFrames — zero external API key required on Streamlit Cloud!
Returns a structured dict: {answer_md, sql, table_df}.
"""
from __future__ import annotations

import re
import pandas as pd


def answer_question(
    question: str,
    df_all: pd.DataFrame,
    df_filtered: pd.DataFrame,
    results: dict,
) -> dict:
    q = (question or "").strip().lower()
    if not q:
        return {
            "answer_md": "Ask me anything about Zippto Night Owl — e.g., **margin by city**, **novelty effect**, **why night loses money**, **forecast**, **refund trap**, **daytime halo**, **best/worst store**, or **CFO decision**.",
            "sql": None,
            "table_df": None,
        }

    ue = results["unit_economics"]
    exp = results["experiment"]
    dq = results["dq"]
    halo = results["bonus_halo"]
    fcst = results["bonus_forecast"]
    sql_ans = results["sql_answers"]

    # 1. Decision / recommendation / CFO / should we shut down / stop
    if any(k in q for k in ["decision", "recommend", "cfo", "shut", "kill", "keep", "fix", "memo", "what should"]):
        scen = pd.DataFrame(ue["scenarios"])[
            ["scenario", "est_8w_orders", "est_8w_cm", "est_cm_per_order", "annualized_cm_lakhs"]
        ].copy()
        scen.columns = ["Scenario", "8W Orders", "8W CM (INR)", "CM/Order (INR)", "Annualized CM (Lakhs)"]
        return {
            "answer_md": (
                "**Decision: Keep & Fix — narrow Night Owl to Bengaluru + Mumbai and end the free-delivery waiver.**\n\n"
                "- **Do NOT shut down everywhere:** Bengaluru (-₹1.77/order) and Mumbai (-₹9.41/order) are already variable-margin positive (+₹49 and +₹48/order before fixed store costs) and within ~2–8 orders/store-night of breakeven.\n"
                "- **Pause Gurugram (-₹50.65/order) & Hyderabad (-₹52.14/order):** Both run at ~23 orders/store-night — half the ~47 needed.\n"
                "- **End free delivery:** The RCT lift collapsed from **+36.6% (W9)** to **-0.03% (W16)** while burning **₹24.73/order** in waived fees. Ending the waiver in BLR+MUM flips 8-week night CM from **-₹6.32L to +₹0.69L** (a **+₹7.01L swing**)."
            ),
            "sql": None,
            "table_df": scen.round(2),
        }

    # 2. Novelty effect / decay / week by week experiment
    if any(k in q for k in ["novelty", "decay", "week 16", "w16", "fade", "wear off", "over time"]):
        wdf = pd.DataFrame(exp["weekly"])[
            ["week", "orders_per_user_fd", "orders_per_user_ctrl", "lift_pct", "p_value"]
        ].copy()
        wdf.columns = ["Week", "FD Orders/User", "Ctrl Orders/User", "Lift (%)", "p-value"]
        return {
            "answer_md": (
                "**Yes — strong novelty effect detected (p = 0.0022).**\n\n"
                "The free-delivery lift peaked at **+36.57% in Week 9** (p = 5.6e-17), fell to **+12.05% by Week 11**, and completely vanished to **-0.03% in Week 16** (0.0842 vs 0.0843 orders/user, p = 0.994).\n\n"
                f"Linear lift decay slope: **{exp['novelty']['lift_slope_pp_per_week']:+.2f} pp/week** (R² = {exp['novelty']['lift_slope_r2']:.2f}). "
                f"User-level paired DiD (W9-10 vs W13-16): **+{exp['novelty']['early_minus_late_decay_did']['diff']:.4f}** orders/user/week (p = {exp['novelty']['early_minus_late_decay_did']['p_value']:.2e})."
            ),
            "sql": sql_ans["Q12"]["sql"],
            "table_df": wdf.round({"FD Orders/User": 4, "Ctrl Orders/User": 4, "Lift (%)": 2}),
        }

    # 3. Experiment / A/B test / free delivery / randomization / SRM
    if any(k in q for k in ["experiment", "a/b", "ab test", "free delivery", "control", "srm", "random", "lift"]):
        rows = [
            ("Night Conversion (%)", f"{exp['itt']['night_conversion']['p_fd']*100:.2f}%", f"{exp['itt']['night_conversion']['p_ctrl']*100:.2f}%", f"{exp['itt']['night_conversion']['diff_pp']:+.2f} pp", f"{exp['itt']['night_conversion']['p_value']:.4f}"),
            ("Night Orders / User", f"{exp['itt']['night_orders_per_user']['mean_fd']:.4f}", f"{exp['itt']['night_orders_per_user']['mean_ctrl']:.4f}", f"{exp['itt']['night_orders_per_user']['lift_pct']:+.2f}%", f"{exp['itt']['night_orders_per_user']['p_value']:.2e}"),
            ("Night AOV (GMV, order-lvl)", f"Rs {exp['order_level']['aov_gmv']['mean_fd']:.2f}", f"Rs {exp['order_level']['aov_gmv']['mean_ctrl']:.2f}", f"Rs {exp['order_level']['aov_gmv']['diff']:+.2f}", f"{exp['order_level']['aov_gmv']['p_value']:.4f}"),
            ("Night Var. CM / User", f"Rs {exp['itt']['night_var_cm_per_user']['mean_fd']:.2f}", f"Rs {exp['itt']['night_var_cm_per_user']['mean_ctrl']:.2f}", f"{exp['itt']['night_var_cm_per_user']['lift_pct']:+.2f}%", f"{exp['itt']['night_var_cm_per_user']['p_value']:.2e}"),
            ("Total (N+D) Var. CM / User", f"Rs {exp['itt']['total_var_cm_per_user']['mean_fd']:.2f}", f"Rs {exp['itt']['total_var_cm_per_user']['mean_ctrl']:.2f}", f"{exp['itt']['total_var_cm_per_user']['lift_pct']:+.2f}%", f"{exp['itt']['total_var_cm_per_user']['p_value']:.4f}"),
        ]
        tdf = pd.DataFrame(rows, columns=["Metric", "Free Delivery", "Control", "Effect", "p-value"])
        return {
            "answer_md": (
                "**Randomization passed cleanly** (SRM p = 0.339, city balance p = 0.493, pre-launch orders p = 0.826).\n\n"
                "Across all 8 weeks, free delivery lifted night orders/user by **+14.85%** (0.7467 vs 0.6501, p = 1.7e-10), "
                "but **did NOT significantly move conversion** (+0.35 pp, p = 0.38) or **AOV** (+₹0.99, p = 0.71), "
                "and **destroyed -₹12.48/user in night variable CM** (-31.0%, p = 5.5e-48). Moreover, the lift vanished to **-0.03%** by Week 16!"
            ),
            "sql": sql_ans["Q12"]["sql"],
            "table_df": tdf,
        }

    # 4. Halo / spillover / habit / day orders of night users
    if any(k in q for k in ["halo", "spillover", "habit", "order more during the day", "day order", "daytime"]):
        bdf = pd.DataFrame(halo["buckets"])
        bdf.columns = ["User Bucket", "Users", "Pre Day Ord/User", "Post Day Ord/User", "Delta", "Delta %"]
        return {
            "answer_md": (
                "**No statistically significant daytime habit/halo found.**\n\n"
                f"- **Causal RCT test (FD vs Control day orders):** {halo['rct_post_day_orders']['diff']:+.4f} ord/user "
                f"({halo['rct_post_day_orders']['lift_pct']:+.2f}%, 95% CI [{halo['rct_post_day_orders']['ci_low']:+.4f}, {halo['rct_post_day_orders']['ci_high']:+.4f}], **p = {halo['rct_post_day_orders']['p_value']:.4f}**).\n"
                f"- **RCT DiD (Post − Pre day orders):** {halo['rct_did_day_orders']['diff']:+.4f} ord/user (p = {halo['rct_did_day_orders']['p_value']:.4f}).\n"
                f"- **Observational DiD (night users vs day-only):** {halo['obs_did_day_orders']['diff']:+.4f} ord/user (p = {halo['obs_did_day_orders']['p_value']:.4f}).\n\n"
                "Even crediting the noisy +0.033 day-order point estimate, free delivery's **total** variable CM/user is still **-₹7.47 (p = 0.020)**."
            ),
            "sql": None,
            "table_df": bdf.round(3),
        }

    # 5. Forecast / next 4 weeks / prediction
    if any(k in q for k in ["forecast", "predict", "next 4", "future", "projection", "week 17", "december"]):
        fdf = pd.DataFrame(fcst["by_city"])[
            ["city", "hist_avg_daily", "fcst_avg_daily", "fcst_4w_orders", "fcst_orders_per_store_night", "projected_4w_cm_inr"]
        ].copy()
        fdf.columns = ["City", "Hist Daily (W15-16)", "Fcst Daily (W17-20)", "4W Orders", "Ord/Store-Night", "Proj. 4W CM (INR)"]
        return {
            "answer_md": (
                f"**4-Week Night Demand Forecast (Nov 23 – Dec 20, 2026): {fcst['total_4w_orders']:,.0f} orders** "
                f"(95% PI: **[{fcst['total_4w_pi95_low']:,.0f}, {fcst['total_4w_pi95_high']:,.0f}]**).\n\n"
                f"- Model: {fcst['model_used']}\n"
                f"- 14-day holdout MAPE: **Ridge {fcst['backtest']['ridge_log_trend_dow']['mape_pct']:.2f}%** vs MA-14 {fcst['backtest']['moving_avg_14d']['mape_pct']:.2f}% vs DOW-Naive {fcst['backtest']['dow_naive']['mape_pct']:.2f}%.\n"
                f"- Projected 4-week night CM if left unchanged (status quo): **₹{fcst['total_4w_projected_cm_status_quo']:,.0f}**."
            ),
            "sql": None,
            "table_df": fdf.round(1),
        }

    # 6. Refund / refund rate / 6-hour lag
    if any(k in q for k in ["refund", "lag", "6 hour", "360"]):
        rt = ue["refund_trap"]
        tdf = pd.DataFrame([
            ("Night (00-04 IST)", f"{rt['night_linked_pct']:.2f}%", f"{rt['night_naive_pct']:.2f}%", f"{rt['night_naive_pct']-rt['night_linked_pct']:+.2f} pp"),
            ("Day (06-24 IST)", f"{rt['day_linked_pct']:.2f}%", f"{rt['day_naive_pct']:.2f}%", f"{rt['day_naive_pct']-rt['day_linked_pct']:+.2f} pp"),
        ], columns=["Daypart", "Linked by order_id (Correct)", "Naive Refund Timestamp", "Bias"])
        return {
            "answer_md": (
                "**Refund rate (linked by base `order_id`): Night 2.72% vs Day 1.81%.**\n\n"
                "Every single refund row (`-R`) is stamped **exactly +360 minutes (6 hours)** after the base order, "
                f"causing **{dq['refund_cross_night_day_boundary']:,} refunds** to cross the night/day boundary "
                f"({dq['refund_day_to_night']:,} day→night, {dq['refund_night_to_day']:,} night→day). Filtering refunds by their own timestamp falsely inflates night refund rate to **3.71%**!"
            ),
            "sql": sql_ans["Q09"]["sql"],
            "table_df": tdf,
        }

    # 7. Data quality / duplicates / UTC / test orders / cleaning
    if any(k in q for k in ["clean", "duplicate", "dup", "utc", "ist", "timezone", "test", "quality", "mess", "raw", "city spelling"]):
        tdf = pd.DataFrame([
            ("Raw rows", f"{dq['raw_total_rows']:,}", "—"),
            ("UTC timestamps (legacy_pos, 'Z')", f"{dq['raw_utc_rows']:,}", f"{dq['utc_flip_total_night_day']:,} rows flip night/day if unfixed"),
            ("Non-canonical city spellings", f"{dq['rows_with_non_canonical_city']:,}", f"{dq['raw_city_unique_count']} spellings → {dq['clean_city_unique_count']} cities"),
            ("Duplicate order_id rows removed", f"{dq['duplicate_order_id_rows_removed']:,}", f"Naive exact dedup catches only {dq['exact_raw_duplicates']:,}"),
            ("Test orders removed (post-dedup)", f"{dq['test_rows_removed_after_dedup']:,}", f"{dq['test_rows_raw']:,} raw (17 overlap w/ dups)"),
            ("Clean unique DELIVERED", f"{dq['clean_delivered_rows']:,}", f"{dq['clean_cancelled_rows']:,} cancelled, {dq['clean_refunded_rows']:,} refunded"),
        ], columns=["Check", "Count", "Impact / Note"])
        return {
            "answer_md": (
                f"**Cleaning reduced {dq['raw_total_rows']:,} raw rows to {dq['clean_delivered_rows']:,} unique delivered orders.**\n\n"
                "The biggest trap: **2,569 of 3,702 duplicate rows** are hidden across different city spellings (`Bombay`/`Mumbai`) or mixed timezones (`legacy_pos` UTC vs `app` IST), so a naive `drop_duplicates()` misses 69% of duplicates!"
            ),
            "sql": sql_ans["Q10"]["sql"],
            "table_df": tdf,
        }

    # 8. Store drill-down / worst store / best store
    if "store" in q:
        sdf = pd.DataFrame(ue["by_store_night"]).sort_values("cm_per_order")
        sdf = sdf[["store_id", "city", "orders", "orders_per_store_night", "store_cost_per_order", "cm_per_order", "total_cm"]]
        sdf.columns = ["Store", "City", "Night Orders", "Ord/Store-Night", "Store Cost/Ord", "CM/Order (INR)", "Total CM (INR)"]
        worst = sdf.iloc[0]
        best = sdf.iloc[-1]
        return {
            "answer_md": (
                f"**Best night store:** `{best['Store']}` ({best['City']}) at **₹{best['CM/Order (INR)']:.2f}/order** ({best['Ord/Store-Night']:.1f} ord/store-night).\n"
                f"**Worst night store:** `{worst['Store']}` ({worst['City']}) at **₹{worst['CM/Order (INR)']:.2f}/order** ({worst['Ord/Store-Night']:.1f} ord/store-night).\n\n"
                "All 16 night-enabled stores had orders on every single one of the 56 nights (0 zero-order store-nights, 896 total store-nights)."
            ),
            "sql": sql_ans["Q07"]["sql"],
            "table_df": sdf.round(2),
        }

    # 9. Specific city or city comparison
    mentioned_cities = [c for c in ["bengaluru", "bangalore", "blr", "mumbai", "bombay", "gurugram", "gurgaon", "hyderabad", "hyd"] if c in q]
    if "city" in q or "cities" in q or "margin" in q or "profit" in q or "loss" in q or "lose" in q or "breakeven" in q or mentioned_cities:
        cdf = pd.DataFrame(ue["by_city_night"])[
            ["city", "orders", "orders_per_store_night", "breakeven_orders_per_sn", "net_rev_per_order", "store_cost_per_order", "cm_per_order", "total_cm"]
        ].sort_values("cm_per_order")
        cdf.columns = ["City", "Night Orders", "Ord/Store-Night", "Breakeven Ord/SN", "Net Rev/Ord", "Store Cost/Ord", "CM/Order (INR)", "Total CM (INR)"]
        return {
            "answer_md": (
                "**Overall night CM/order is -₹21.52** (vs **+₹97.17** day) — **total 8-week night loss: -₹631,513**.\n\n"
                "Crucially, night orders are **variable-margin POSITIVE (+₹48.71/order before fixed store costs)**. The loss is driven by spreading ₹2,300/store-night over too few orders in smaller cities:\n"
                "- **Bengaluru:** -₹1.77/order (45.0 vs 46.6 breakeven)\n"
                "- **Mumbai:** -₹9.41/order (40.1 vs 47.9 breakeven)\n"
                "- **Gurugram:** -₹50.65/order (23.4 vs 48.2 breakeven)\n"
                "- **Hyderabad (worst):** -₹52.14/order (22.6 vs 46.3 breakeven)"
            ),
            "sql": sql_ans["Q07"]["sql"],
            "table_df": cdf.round(2),
        }

    # 10. Repeat rate / loyalty / habit metric
    if any(k in q for k in ["repeat", "retention", "loyalty"]):
        r = sql_ans["Q08"]["rows"][0]
        return {
            "answer_md": (
                f"**Night repeat rate is {r['night_repeat_rate_pct']:.2f}%** — of **{int(r['night_customers']):,}** customers "
                f"with at least 1 night order since launch, **{int(r['repeat_night_customers']):,}** placed 2 or more.\n\n"
                "Note: in the free-delivery arm, repeat rate among converters is 88.1% vs 83.3% in control (+4.9 pp), though this mixes causal effect with slight conversion selection and the early novelty surge."
            ),
            "sql": sql_ans["Q08"]["sql"],
            "table_df": pd.DataFrame(sql_ans["Q08"]["rows"]),
        }

    # 11. On-time / promised / delivery time / SLA
    if any(k in q for k in ["on-time", "on time", "sla", "late", "minute", "promised", "fast"]):
        return {
            "answer_md": (
                "**On-time % since launch: Night 80.31% vs Day 66.58%.**\n\n"
                "**Important caveat:** Night orders are promised **15 minutes**, whereas Day orders are promised **10 minutes**! "
                "The higher night SLA reflects the easier 15-minute promise window, not necessarily faster riders."
            ),
            "sql": sql_ans["Q05"]["sql"],
            "table_df": pd.DataFrame(sql_ans["Q05"]["rows"]),
        }

    # 12. GMV / revenue / AOV / share
    if any(k in q for k in ["gmv", "revenue", "aov", "basket", "share", "how many orders"]):
        q02 = pd.DataFrame(sql_ans["Q02"]["rows"])
        return {
            "answer_md": (
                f"**Since launch (Weeks 9-16):** 173,726 delivered orders (**16.89% night**, 29,343 night orders).\n"
                f"- **AOV (GMV):** Night **₹475.08** vs Day **₹575.30** (-17.4% smaller baskets at night).\n"
                f"- **Total Net GMV by city:** ranked below (#1 Bengaluru ₹3.21 Cr)."
            ),
            "sql": sql_ans["Q02"]["sql"],
            "table_df": q02,
        }

    # 13. Current filtered slice fallback summary
    n = len(df_filtered)
    if n == 0:
        return {"answer_md": "No rows match your current sidebar filters. Try widening the filters!", "sql": None, "table_df": None}
    gmv = df_filtered["gmv"].sum()
    aov = df_filtered["gmv"].mean()
    cm = df_filtered["contribution_margin"].mean()
    ot = df_filtered["is_on_time"].mean() * 100
    return {
        "answer_md": (
            f"For your **currently filtered slice** ({n:,} delivered orders):\n"
            f"- **Gross GMV:** ₹{gmv:,.2f}  |  **AOV:** ₹{aov:,.2f}\n"
            f"- **Contribution Margin / order:** ₹{cm:,.2f}  |  **On-time %:** {ot:.2f}%\n\n"
            "Try asking about **novelty effect**, **margin by city**, **worst store**, **experiment lift**, "
            "**refund trap**, **daytime halo**, **4-week forecast**, **data quality**, or **CFO decision**!"
        ),
        "sql": None,
        "table_df": None,
    }
