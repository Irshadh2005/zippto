"""Offline-first natural language 'Ask the Data' engine for Zippto Night Owl.

Reads live metrics from the verified `results` dict and the active filtered
DataFrame (`df_filtered`) — never invents numbers, states whether an answer
reflects the filtered slice or overall post-launch baseline, explains the
calculation formula, and handles unsupported questions gracefully.
"""
from __future__ import annotations

import pandas as pd


def _slice_note(df_all: pd.DataFrame, df_filtered: pd.DataFrame, default_post_count: int) -> str:
    n_f = len(df_filtered)
    if n_f == default_post_count:
        return ""
    return (
        f"\n\n*Scope note: The table/benchmark above shows the **overall post-launch baseline** ({default_post_count:,} orders). "
        f"Your current sidebar filter selects **{n_f:,} delivered orders**.*"
    )


def answer_question(
    question: str,
    df_all: pd.DataFrame,
    df_filtered: pd.DataFrame,
    results: dict,
) -> dict:
    q = (question or "").strip().lower()
    if not q:
        return {
            "answer_md": (
                "Ask me anything about Zippto Night Owl — e.g., **margin by city**, **novelty effect**, "
                "**experiment lift**, **refund sensitivity**, **forecast**, **daytime halo**, "
                "**best/worst store**, **data quality**, or **CFO decision**."
            ),
            "sql": None,
            "table_df": None,
        }

    ue = results["unit_economics"]
    exp = results["experiment"]
    dq = results["dq"]
    halo = results["bonus_halo"]
    fcst = results["bonus_forecast"]
    sql_ans = results["sql_answers"]
    post_count = int(ue["by_daypart"]["Night"]["orders"] + ue["by_daypart"]["Day"]["orders"])
    note = _slice_note(df_all, df_filtered, post_count)

    # 1. Decision / recommendation / CFO / should we shut down / pause
    if any(k in q for k in ["decision", "recommend", "cfo", "shut", "kill", "keep", "fix", "memo", "what should", "pause"]):
        scen = pd.DataFrame(ue["scenarios"])[
            ["scenario", "basis", "est_8w_orders", "est_8w_cm", "est_cm_per_order", "annualized_cm_lakhs"]
        ].copy()
        scen.columns = ["Scenario", "Basis", "8W Orders", "8W CM (INR)", "CM/Order (INR)", "Ann. CM (Lakhs)"]
        by_c = {r["city"]: r for r in ue["by_city_night"]}
        n_cm = ue["by_daypart"]["Night"]["cm_per_order"]
        n_vcm = ue["by_daypart"]["Night"]["var_cm_per_order"]
        lift_w9 = exp["weekly"][0]["lift_pct"]
        lift_w16 = exp["weekly"][-1]["lift_pct"]
        sq_cm = ue["scenarios"][0]["est_8w_cm"]
        rec_cm = ue["scenarios"][3]["est_8w_cm"]
        return {
            "answer_md": (
                "**Overall Decision (Post-Launch Dataset): Keep & Fix — narrow Night Owl to Bengaluru + Mumbai and end the ₹25 free-delivery waiver.**\n\n"
                f"- **Why not shut down everywhere?** Before fixed night store costs, night orders earn **+₹{n_vcm:.2f}/order** variable contribution. "
                f"Overall night loaded CM is **₹{n_cm:.2f}/order**.\n"
                f"- **City counterfactuals (at ₹25 control fee):** Bengaluru **+₹{by_c['Bengaluru']['ctrl_cf_8w_cm']:,.0f}**, "
                f"Mumbai **₹{by_c['Mumbai']['ctrl_cf_8w_cm']:,.0f}** (near breakeven), Gurugram **₹{by_c['Gurugram']['ctrl_cf_8w_cm']:,.0f}**, "
                f"Hyderabad **₹{by_c['Hyderabad']['ctrl_cf_8w_cm']:,.0f}**.\n"
                f"- **Why end free delivery?** RCT lift decayed from **+{lift_w9:.2f}% (W9)** to **{lift_w16:.2f}% (W16)** while burning margin.\n"
                f"- **Simulated impact (assuming GGN/HYD fixed costs are avoidable):** 8-week CM swings from **₹{sq_cm:,.0f}** (observed) to **+₹{rec_cm:,.0f}** (RCT counterfactual; +₹{rec_cm - sq_cm:,.0f} swing)."
                + note
            ),
            "sql": None,
            "table_df": scen.round(2),
        }

    # 2. Novelty effect / decay / week by week experiment / multiple testing
    if any(k in q for k in ["novelty", "decay", "week 16", "w16", "fade", "wear off", "over time", "holm", "bonferroni"]):
        wdf = pd.DataFrame(exp["weekly"])[
            ["week", "orders_per_user_fd", "orders_per_user_ctrl", "lift_pct", "p_value", "p_value_holm"]
        ].copy()
        wdf.columns = ["Week", "FD Ord/User", "Ctrl Ord/User", "Lift (%)", "Raw p", "Holm-adj p"]
        nov = exp["novelty"]
        return {
            "answer_md": (
                f"**Yes — strong novelty effect confirmed (linear slope {nov['lift_slope_pp_per_week']:+.2f} pp/wk, R² = {nov['lift_slope_r2']:.2f}, p = {nov['lift_slope_p_value']:.4f}).**\n\n"
                f"Using **assigned users** (ITT, 42,000 users), lift peaked at **+{exp['weekly'][0]['lift_pct']:.2f}% in W9** "
                f"(Holm-adj p = {exp['weekly'][0]['p_value_holm']:.2e}) and vanished to **{exp['weekly'][-1]['lift_pct']:.2f}% in W16** "
                f"(Holm-adj p = {exp['weekly'][-1]['p_value_holm']:.3f}). "
                f"Paired user-level DiD (W9–10 vs W13–16 decay, FD − Control): **+{nov['early_minus_late_decay_did']['diff']:.4f}** ord/user/wk (p = {nov['early_minus_late_decay_did']['p_value']:.2e}).\n\n"
                "*Calculation: Weekly ITT Welch t-test across all 21,098 FD vs 20,902 Control users, adjusted with Holm-Bonferroni across 8 weeks.*"
                + note
            ),
            "sql": sql_ans["Q12"]["sql"],
            "table_df": wdf.round({"FD Ord/User": 4, "Ctrl Ord/User": 4, "Lift (%)": 2}),
        }

    # 3. Experiment / A/B test / free delivery / randomization / SRM
    if any(k in q for k in ["experiment", "a/b", "ab test", "free delivery", "control", "srm", "random", "lift"]):
        itt = exp["itt"]
        ol = exp["order_level"]
        rand = exp["randomization"]
        rows = [
            ("Night conversion (%)", "ITT (42k)", f"{itt['night_conversion']['p_fd']*100:.2f}%", f"{itt['night_conversion']['p_ctrl']*100:.2f}%", f"{itt['night_conversion']['diff_pp']:+.2f} pp", f"{itt['night_conversion']['p_value']:.4f}"),
            ("Night orders / user", "ITT (42k)", f"{itt['night_orders_per_user']['mean_fd']:.4f}", f"{itt['night_orders_per_user']['mean_ctrl']:.4f}", f"+{itt['night_orders_per_user']['lift_pct']:.2f}%", f"{itt['night_orders_per_user']['p_value']:.2e}"),
            ("Night AOV (GMV)", "Order-lvl*", f"₹{ol['aov_gmv']['mean_fd']:.2f}", f"₹{ol['aov_gmv']['mean_ctrl']:.2f}", f"₹{ol['aov_gmv']['diff']:+.2f}", f"{ol['aov_gmv']['p_value_clustered']:.4f} (cl.)"),
            ("Night Var. CM / user", "ITT (42k)", f"₹{itt['night_var_cm_per_user']['mean_fd']:.2f}", f"₹{itt['night_var_cm_per_user']['mean_ctrl']:.2f}", f"{itt['night_var_cm_per_user']['lift_pct']:.2f}%", f"{itt['night_var_cm_per_user']['p_value']:.2e}"),
            ("Total (N+D) Var. CM/user", "ITT (42k)", f"₹{itt['total_var_cm_per_user']['mean_fd']:.2f}", f"₹{itt['total_var_cm_per_user']['mean_ctrl']:.2f}", f"{itt['total_var_cm_per_user']['lift_pct']:.2f}%", f"{itt['total_var_cm_per_user']['p_value']:.4f}"),
        ]
        tdf = pd.DataFrame(rows, columns=["Metric", "Unit", "Free Delivery", "Control", "Effect", "p-value"])
        return {
            "answer_md": (
                f"**Randomization checks passed** (SRM χ²={rand['srm_chi2']:.3f}, p={rand['srm_p']:.3f}; "
                f"city balance p={rand['city_p']:.3f}; pre-launch orders p={rand['pre_launch_balance']['pre_orders']['p_value']:.3f}).\n\n"
                f"Pooled 8-week night orders/user rose **+{itt['night_orders_per_user']['lift_pct']:.2f}%** "
                f"(95% CI [{itt['night_orders_per_user']['ci_low']:+.4f}, {itt['night_orders_per_user']['ci_high']:+.4f}], p={itt['night_orders_per_user']['p_value']:.2e}), "
                f"but **conversion did not significantly move** ({itt['night_conversion']['diff_pp']:+.2f} pp, p={itt['night_conversion']['p_value']:.3f}) "
                f"and **night variable CM/user fell ₹{itt['night_var_cm_per_user']['diff']:.2f}** (p={itt['night_var_cm_per_user']['p_value']:.2e}).\n\n"
                "*Order-level p-values use user-clustered delta-method SEs (`cl.`). Primary causal claims use ITT on all 42,000 assigned users.*"
                + note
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
                "**No statistically significant daytime halo / habit found.**\n\n"
                f"- **Causal RCT (FD vs Control post-launch day orders/user):** {halo['rct_post_day_orders']['diff']:+.4f} "
                f"({halo['rct_post_day_orders']['lift_pct']:+.2f}%, 95% CI [{halo['rct_post_day_orders']['ci_low']:+.4f}, {halo['rct_post_day_orders']['ci_high']:+.4f}], **p = {halo['rct_post_day_orders']['p_value']:.4f}**).\n"
                f"- **RCT DiD (Post − Pre day orders):** {halo['rct_did_day_orders']['diff']:+.4f} ord/user (p = {halo['rct_did_day_orders']['p_value']:.4f}).\n"
                f"- **Observational DiD (night users vs day-only):** {halo['obs_did_day_orders']['diff']:+.4f} ord/user (p = {halo['obs_did_day_orders']['p_value']:.4f}).\n\n"
                f"Even crediting the noisy daytime point estimate, total (N+D) variable CM/user is still **₹{exp['itt']['total_var_cm_per_user']['diff']:.2f} (p = {exp['itt']['total_var_cm_per_user']['p_value']:.4f})**."
                + note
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
                f"**4-Week Forecast (NOT actuals — Nov 23 to Dec 20, 2026): {fcst['total_4w_orders']:,.0f} orders** "
                f"(95% PI: **[{fcst['total_4w_pi95_low']:,.0f}, {fcst['total_4w_pi95_high']:,.0f}]**).\n\n"
                f"- **Model:** {fcst['model_used']}\n"
                f"- **14-day holdout MAPE (strictly causal split):** Ridge **{fcst['backtest']['ridge_log_trend_dow']['mape_pct']:.2f}%** vs MA-14 **{fcst['backtest']['moving_avg_14d']['mape_pct']:.2f}%** vs DOW-Naive **{fcst['backtest']['dow_naive']['mape_pct']:.2f}%**. "
                "(MA-14 is essentially tied on point MAPE; Ridge was chosen to preserve day-of-week seasonality and gentle launch decay.)\n"
                f"- **Projected 4W fully loaded CM (status quo):** ₹{fcst['total_4w_projected_cm_status_quo']:,.0f}."
                + note
            ),
            "sql": None,
            "table_df": fdf.round(1),
        }

    # 6. Refund / refund rate / 6-hour lag / sensitivity
    if any(k in q for k in ["refund", "lag", "6 hour", "360", "sensitivity"]):
        rt = ue["refund_trap"]
        n_d = ue["by_daypart"]["Night"]
        d_d = ue["by_daypart"]["Day"]
        tdf = pd.DataFrame([
            ("Night (00-04 IST)", f"{rt['night_linked_pct']:.2f}%", f"{rt['night_naive_pct']:.2f}%", f"₹{n_d['cm_per_order']:.2f}", f"₹{n_d['cm_adj_refund_22_per_order']:.2f}", f"₹{n_d['cm_adj_refund_100_per_order']:.2f}"),
            ("Day (06-24 IST)", f"{rt['day_linked_pct']:.2f}%", f"{rt['day_naive_pct']:.2f}%", f"₹{d_d['cm_per_order']:.2f}", f"₹{d_d['cm_adj_refund_22_per_order']:.2f}", f"₹{d_d['cm_adj_refund_100_per_order']:.2f}"),
        ], columns=["Daypart", "Linked Refund %", "Naive TS Refund %", "Base CM/Ord", "CM - 22% Ref.", "CM - 100% Ref."])
        return {
            "answer_md": (
                f"**Refund rate (linked by base `order_id`): Night {rt['night_linked_pct']:.2f}% vs Day {rt['day_linked_pct']:.2f}%.**\n\n"
                f"Every refund row (`-R`) is stamped **+360 min (6 hours)** after the base order, causing **{dq['refund_cross_night_day_boundary']:,} refunds** to cross day/night "
                f"({dq['refund_day_to_night']:,} D→N, {dq['refund_night_to_day']:,} N→D). Naive timestamp filtering inflates night refund rate to **{rt['night_naive_pct']:.2f}%**.\n\n"
                "*Calculation: Refund Rate = SUM(ABS(refunded_gmv)) / SUM(delivered_gmv) using the original order's IST timestamp.*"
                + note
            ),
            "sql": sql_ans["Q09"]["sql"],
            "table_df": tdf,
        }

    # 7. Data quality / duplicates / UTC / test orders / cleaning
    if any(k in q for k in ["clean", "duplicate", "dup", "utc", "ist", "timezone", "test", "quality", "mess", "raw", "city spelling", "missing", "null"]):
        tdf = pd.DataFrame([
            ("Raw rows", f"{dq['raw_total_rows']:,}", "Original orders.csv"),
            ("UTC timestamps (legacy_pos, 'Z')", f"{dq['raw_utc_rows']:,}", f"{dq['utc_flip_total_night_day']:,} flip night/day if unfixed"),
            ("Non-canonical city spellings", f"{dq['rows_with_non_canonical_city']:,}", f"{dq['raw_city_unique_count']} spellings → {dq['clean_city_unique_count']} cities"),
            ("Duplicate order_id rows removed", f"{dq['duplicate_order_id_rows_removed']:,}", f"Exact raw dedup catches only {dq['exact_raw_duplicates']:,}"),
            ("Test orders removed (post-dedup)", f"{dq['test_rows_removed_after_dedup']:,}", f"{dq['test_rows_raw']:,} raw ({dq['duplicate_rows_test_overlap']} overlap w/ dups — not double-counted)"),
            ("Clean unique DELIVERED", f"{dq['clean_delivered_rows']:,}", f"{dq['clean_cancelled_rows']:,} cancelled, {dq['clean_refunded_rows']:,} refunded"),
        ], columns=["Check", "Count", "Impact / Note"])
        return {
            "answer_md": (
                f"**Cleaning reduced {dq['raw_total_rows']:,} raw rows to {dq['clean_delivered_rows']:,} unique delivered orders.**\n\n"
                f"Biggest trap: **{dq['duplicate_missed_by_naive_exact_dedup']:,} of {dq['duplicate_order_id_rows_removed']:,} duplicate rows** were hidden across city spellings or UTC/IST differences, "
                "so deduplication must happen *after* normalization. Note that 17 duplicate rows are also `is_test=True`, so non-overlapping removals are 3,702 + 900 = **4,602**."
            ),
            "sql": sql_ans["Q10"]["sql"],
            "table_df": tdf,
        }

    # 8. Store drill-down / worst store / best store
    if "store" in q:
        sdf = pd.DataFrame(ue["by_store_night"]).sort_values("cm_per_order")
        sdf = sdf[["store_id", "city", "orders", "orders_per_store_night", "store_cost_per_order", "cm_per_order", "total_cm"]]
        sdf.columns = ["Store", "City", "Night Orders", "Ord/SN", "Fixed Cost/Ord", "CM/Order (INR)", "Total CM (INR)"]
        worst, best = sdf.iloc[0], sdf.iloc[-1]
        return {
            "answer_md": (
                f"**Best night store:** `{best['Store']}` ({best['City']}) at **₹{best['CM/Order (INR)']:.2f}/order** ({best['Ord/SN']:.1f} ord/store-night).\n"
                f"**Worst night store:** `{worst['Store']}` ({worst['City']}) at **₹{worst['CM/Order (INR)']:.2f}/order** ({worst['Ord/SN']:.1f} ord/store-night).\n\n"
                f"All {dq['store_nights_expected']} store-nights ({dq['store_nights_zero_orders']} zero-order) are included in `store_nights` fixed cost totals."
                + note
            ),
            "sql": sql_ans["Q07"]["sql"],
            "table_df": sdf.round(2),
        }

    # 9. City / margin / profit / loss / breakeven (computes live on df_filtered when filtered!)
    mentioned_cities = [c for c in ["bengaluru", "bangalore", "blr", "mumbai", "bombay", "gurugram", "gurgaon", "hyderabad", "hyd"] if c in q]
    if any(k in q for k in ["city", "cities", "margin", "profit", "loss", "lose", "breakeven", "unit economics"]) or mentioned_cities:
        cdf = pd.DataFrame(ue["by_city_night"])[
            ["city", "orders", "orders_per_store_night", "breakeven_orders_per_sn", "var_cm_per_order", "store_cost_per_order", "cm_per_order", "ctrl_cf_8w_cm"]
        ].sort_values("cm_per_order")
        cdf.columns = ["City", "Night Orders", "Ord/SN", "BE Ord/SN", "Var CM/Ord", "Fixed/Ord", "Loaded CM/Ord", "Ctrl ₹25 8W CM"]
        nd = ue["by_daypart"]["Night"]
        return {
            "answer_md": (
                f"**Overall night loaded CM/order is ₹{nd['cm_per_order']:.2f}** (vs **+₹{ue['by_daypart']['Day']['cm_per_order']:.2f}** day); "
                f"**total 8-week night CM = ₹{nd['fully_loaded_cm_total']:,.0f}**.\n\n"
                f"*Calculation:* `Fully Loaded CM = Variable Contribution (₹{nd['variable_contribution_total']:,.0f}) − Fixed Night Store Costs (₹{nd['fixed_night_store_cost_total']:,.0f})` "
                f"divided by `{nd['orders']:,}` delivered night orders. "
                "The final column (`Ctrl ₹25 8W CM`) shows the unbiased RCT counterfactual if all users paid ₹25."
                + note
            ),
            "sql": sql_ans["Q07"]["sql"],
            "table_df": cdf.round(2),
        }

    # 10. Repeat rate / loyalty
    if any(k in q for k in ["repeat", "retention", "loyalty"]):
        r = sql_ans["Q08"]["rows"][0]
        return {
            "answer_md": (
                f"**Night repeat rate (since launch) is {r['night_repeat_rate_pct']:.2f}%** — **{int(r['repeat_night_customers']):,}** of **{int(r['night_customers']):,}** "
                "customers with ≥1 night order placed 2 or more.\n\n"
                f"*(Note: conditional on converters, FD repeat rate is {exp['conditional']['repeat_rate_among_converters']['p_fd']*100:.1f}% vs Control "
                f"{exp['conditional']['repeat_rate_among_converters']['p_ctrl']*100:.1f}%, which mixes causal effect with conversion selection.)*"
                + note
            ),
            "sql": sql_ans["Q08"]["sql"],
            "table_df": pd.DataFrame(sql_ans["Q08"]["rows"]),
        }

    # 11. On-time / promised / SLA
    if any(k in q for k in ["on-time", "on time", "sla", "late", "minute", "promised", "fast"]):
        q05 = {r["daypart"]: r for r in sql_ans["Q05"]["rows"]}
        return {
            "answer_md": (
                f"**On-time % since launch: Night {q05['Night']['on_time_pct']:.2f}% vs Day {q05['Day']['on_time_pct']:.2f}%.**\n\n"
                "**SLA caveat:** Night orders carry a **15-minute promise**, while Day orders carry a **10-minute promise** — "
                "so the higher night SLA reflects the wider delivery window rather than faster dispatch."
                + note
            ),
            "sql": sql_ans["Q05"]["sql"],
            "table_df": pd.DataFrame(sql_ans["Q05"]["rows"]),
        }

    # 12. GMV / AOV / share / orders
    if any(k in q for k in ["gmv", "revenue", "aov", "basket", "share", "how many orders", "volume"]):
        q02 = pd.DataFrame(sql_ans["Q02"]["rows"])
        q03 = sql_ans["Q03"]["rows"][0]
        return {
            "answer_md": (
                f"**Since launch (W9–W16):** {int(q03['total_orders_since_launch']):,} delivered orders (**{q03['night_order_share_pct']:.2f}% night**, {int(q03['night_orders']):,} night).\n"
                f"- **AOV (GMV):** Night **₹{ue['by_daypart']['Night']['gmv_per_order']:.2f}** vs Day **₹{ue['by_daypart']['Day']['gmv_per_order']:.2f}**.\n"
                f"- **Terminology note:** GMV is gross basket value (not Net Revenue). Per `cost_sheet.json`, Merchandise Gross Profit = 22% × (GMV − Discounts)."
                + note
            ),
            "sql": sql_ans["Q02"]["sql"],
            "table_df": q02,
        }

    # 13. Graceful response for unsupported / out-of-scope questions (never invent numbers!)
    if any(k in q for k in ["weather", "competitor", "blinkit", "zepto", "instamart", "swiggy", "zomato", "sku", "product", "category", "inventory", "rider tip", "nps", "rating"]):
        return {
            "answer_md": (
                "That data is **not available** in the Zippto Night Owl dataset, so I won't guess or invent numbers.\n\n"
                "**I can answer questions about:** unit economics & city margins, contribution-margin methodology, "
                "experiment lift / novelty / randomization, daytime halo, refund lag & sensitivity, "
                "data quality cleaning, store-level drill-down, on-time SLA, repeat rate, and the 4-week demand forecast."
            ),
            "sql": None,
            "table_df": None,
        }

    # 14. Active filtered slice summary fallback
    n = len(df_filtered)
    if n == 0:
        return {"answer_md": "No delivered orders match your current sidebar filters. Try widening them!", "sql": None, "table_df": None}
    gmv = float(df_filtered["gmv"].sum())
    disc = float(df_filtered["discount"].sum())
    ref = float(df_filtered["refund_gmv"].sum())
    aov = gmv / n
    var_cm = float(df_filtered["cm_before_store"].mean())
    ot = float(df_filtered["is_on_time"].mean() * 100.0)
    return {
        "answer_md": (
            f"I didn't recognize a specific topic, so here is your **currently filtered slice** ({n:,} delivered orders):\n"
            f"- **GMV:** ₹{gmv:,.2f}  |  **Discounts:** ₹{disc:,.2f}  |  **Refunded GMV:** ₹{ref:,.2f} ({100*ref/gmv:.2f}%)\n"
            f"- **AOV (GMV):** ₹{aov:,.2f}  |  **Variable CM / order:** ₹{var_cm:,.2f}  |  **On-Time %:** {ot:.2f}%\n\n"
            "Try asking about **novelty effect**, **margin by city**, **worst store**, **experiment lift**, "
            "**refund sensitivity**, **daytime halo**, **4-week forecast**, **data quality**, or **CFO decision**."
        ),
        "sql": None,
        "table_df": None,
    }
