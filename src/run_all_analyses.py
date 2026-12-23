"""Execute all SQL answers, unit economics, experiment readout, bonus analyses, and charts.

Outputs:
  - data/processed/analysis_results.json   (all structured tables & stats for report/app)
  - data/processed/answers_12.csv          (the 12 questions answer table)
  - data/processed/forecast_4w.csv         (4-week night demand forecast by date & city)
  - reports/figures/*.png                  (publication-grade charts for PDF report & CFO memo)
"""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd
from scipy import stats
from sklearn.linear_model import Ridge

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data" / "processed"
SQL_PATH = ROOT / "sql" / "12_questions.sql"
FIG_DIR = ROOT / "reports" / "figures"
FIG_DIR.mkdir(parents=True, exist_ok=True)

# Clean modern palette matching Streamlit dashboard
NAVY = "#0F172A"
SLATE = "#475569"
TEAL = "#0D9488"
INDIGO = "#4F46E5"
AMBER = "#D97706"
CORAL = "#E11D48"
EMERALD = "#059669"
LIGHT_BG = "#F8FAFC"
GRID = "#E2E8F0"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "axes.edgecolor": "#CBD5E1",
    "axes.linewidth": 0.8,
    "axes.facecolor": "white",
    "figure.facecolor": "white",
    "axes.grid": True,
    "grid.color": GRID,
    "grid.linewidth": 0.6,
    "grid.alpha": 0.9,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.titlesize": 12,
    "axes.titleweight": "bold",
    "axes.labelsize": 10,
    "xtick.labelsize": 9,
    "ytick.labelsize": 9,
})

CITY_ORDER = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
CITY_COLORS = {
    "Bengaluru": INDIGO,
    "Mumbai": TEAL,
    "Gurugram": AMBER,
    "Hyderabad": CORAL,
}
BAND_ORDER = [
    "Night (00-04)",
    "Morning (06-12)",
    "Afternoon (12-17)",
    "Evening (17-22)",
    "Late Evening (22-24)",
]


def parse_sql_blocks(sql_text: str) -> dict[str, str]:
    pattern = re.compile(r"--\s*(Q\d{2}):[^\n]*\n(.*?)(?=\n--\s*Q\d{2}:|\Z)", re.S)
    blocks = {}
    for m in pattern.finditer(sql_text):
        qid = m.group(1)
        body_lines = [ln for ln in m.group(2).splitlines() if not ln.strip().startswith("--")]
        query = "\n".join(body_lines).strip()
        if query:
            blocks[qid] = query
    return blocks


def welch_diff_ci(a: np.ndarray, b: np.ndarray, alpha: float = 0.05) -> dict:
    """Welch two-sample t-test and 95% CI for mean(a) - mean(b)."""
    n1, n2 = len(a), len(b)
    m1, m2 = float(np.mean(a)), float(np.mean(b))
    v1, v2 = float(np.var(a, ddof=1)), float(np.var(b, ddof=1))
    diff = m1 - m2
    se = np.sqrt(v1 / n1 + v2 / n2)
    t_stat = diff / se if se > 0 else 0.0
    df_w = (v1 / n1 + v2 / n2) ** 2 / ((v1 / n1) ** 2 / (n1 - 1) + (v2 / n2) ** 2 / (n2 - 1)) if se > 0 else (n1 + n2 - 2)
    t_crit = stats.t.ppf(1 - alpha / 2, df_w)
    p_val = float(2 * stats.t.sf(abs(t_stat), df_w))
    lift_pct = (diff / m2 * 100.0) if m2 != 0 else np.nan
    return {
        "mean_fd": m1,
        "mean_ctrl": m2,
        "diff": float(diff),
        "se": float(se),
        "ci_low": float(diff - t_crit * se),
        "ci_high": float(diff + t_crit * se),
        "lift_pct": float(lift_pct) if np.isfinite(lift_pct) else None,
        "t_stat": float(t_stat),
        "p_value": p_val,
        "df": float(df_w),
    }


def prop_diff_ci(x1: int, n1: int, x2: int, n2: int, alpha: float = 0.05) -> dict:
    """Two-proportion z-test and Wald 95% CI for p1 - p2."""
    p1 = x1 / n1
    p2 = x2 / n2
    diff = p1 - p2
    p_pool = (x1 + x2) / (n1 + n2)
    se_pool = np.sqrt(p_pool * (1 - p_pool) * (1 / n1 + 1 / n2))
    z_stat = diff / se_pool if se_pool > 0 else 0.0
    p_val = float(2 * stats.norm.sf(abs(z_stat)))
    se_wald = np.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
    z_crit = stats.norm.ppf(1 - alpha / 2)
    return {
        "p_fd": float(p1),
        "p_ctrl": float(p2),
        "diff_pp": float(diff * 100.0),
        "ci_low_pp": float((diff - z_crit * se_wald) * 100.0),
        "ci_high_pp": float((diff + z_crit * se_wald) * 100.0),
        "rel_lift_pct": float((p1 - p2) / p2 * 100.0) if p2 > 0 else None,
        "z_stat": float(z_stat),
        "p_value": p_val,
    }


def run_sql_questions(conn: sqlite3.Connection) -> tuple[dict, pd.DataFrame]:
    sql_text = SQL_PATH.read_text(encoding="utf-8")
    blocks = parse_sql_blocks(sql_text)
    sql_outputs = {}
    for qid in sorted(blocks):
        df = pd.read_sql_query(blocks[qid], conn)
        sql_outputs[qid] = {
            "sql": blocks[qid],
            "rows": df.to_dict(orient="records"),
        }
    return sql_outputs, blocks


def build_answers_table(sql_outputs: dict, blocks: dict) -> pd.DataFrame:
    q01 = sql_outputs["Q01"]["rows"][0]
    q02 = sql_outputs["Q02"]["rows"]
    q03 = sql_outputs["Q03"]["rows"][0]
    q04 = {r["daypart"]: r for r in sql_outputs["Q04"]["rows"]}
    q05 = {r["daypart"]: r for r in sql_outputs["Q05"]["rows"]}
    q06 = {r["daypart"]: r for r in sql_outputs["Q06"]["rows"]}
    q07 = sql_outputs["Q07"]["rows"][0]
    q08 = sql_outputs["Q08"]["rows"][0]
    q09 = {r["daypart"]: r for r in sql_outputs["Q09"]["rows"]}
    q10 = sql_outputs["Q10"]["rows"][0]
    q11 = sql_outputs["Q11"]["rows"][0]
    q12 = {r["experiment_group"]: r for r in sql_outputs["Q12"]["rows"]}

    q02_str = " | ".join(
        f"#{r['city_rank']} {r['city']}: Rs {r['net_gmv_inr']:,.2f}" for r in q02
    )
    rows = [
        ("Q01", "Delivered orders after cleaning (all 16 weeks)", f"{int(q01['delivered_orders_all_16_weeks']):,}"),
        ("Q02", "Net GMV (GMV - refunds) by city since launch, ranked", q02_str),
        ("Q03", "Share of orders since launch that are night orders (%)", f"{q03['night_order_share_pct']:.2f}% ({int(q03['night_orders']):,} / {int(q03['total_orders_since_launch']):,})"),
        ("Q04", "AOV (GMV) of night and day orders since launch", f"Night: Rs {q04['Night']['aov_gmv_inr']:.2f} | Day: Rs {q04['Day']['aov_gmv_inr']:.2f}"),
        ("Q05", "On-time % (delivered <= promised) since launch", f"Night: {q05['Night']['on_time_pct']:.2f}% | Day: {q05['Day']['on_time_pct']:.2f}%"),
        ("Q06", "Contribution margin per order since launch (incl. zero-order store-nights)", f"Night: Rs {q06['Night']['contribution_margin_per_order_inr']:.2f} | Day: Rs {q06['Day']['contribution_margin_per_order_inr']:.2f}"),
        ("Q07", "City with most negative contribution margin per night order", f"{q07['city']} (Rs {q07['cm_per_night_order_inr']:.2f} / night order; total Rs {q07['total_cm_inr']:,.2f})"),
        ("Q08", "Night repeat rate (% with >=2 night orders since launch)", f"{q08['night_repeat_rate_pct']:.2f}% ({int(q08['repeat_night_customers']):,} / {int(q08['night_customers']):,})"),
        ("Q09", "Refund rate (refunded GMV / GMV) since launch", f"Night: {q09['Night']['refund_rate_pct']:.2f}% | Day: {q09['Day']['refund_rate_pct']:.2f}%"),
        ("Q10", "Duplicate order rows removed", f"{int(q10['duplicate_order_rows_removed']):,} (exact raw dups: 1,133; cross-city/UTC-IST dups caught: 2,569)"),
        ("Q11", "Raw rows with timestamps stamped in UTC", f"{int(q11['raw_utc_rows']):,} (legacy_pos, all ending in 'Z')"),
        ("Q12", "Night orders/assigned user (free_delivery vs control) & % lift", f"free_delivery: {q12['free_delivery']['night_orders_per_assigned_user']:.4f} | control: {q12['control']['night_orders_per_assigned_user']:.4f} | Lift: +{q12['free_delivery']['pct_lift_fd_vs_control']:.2f}%"),
    ]
    ans_df = pd.DataFrame(rows, columns=["id", "question", "answer"])
    ans_df["sql_query"] = [blocks[r[0]] for r in rows]
    return ans_df


def holm_bonferroni(p_values: list[float]) -> list[float]:
    """Holm-Bonferroni step-down adjusted p-values (controls family-wise error rate)."""
    m = len(p_values)
    p_arr = np.asarray(p_values, dtype=float)
    order = np.argsort(p_arr)
    adj = np.empty(m, dtype=float)
    for rank, idx in enumerate(order):
        adj[idx] = min(1.0, (m - rank) * p_arr[idx])
    for i in range(1, m):
        adj[order[i]] = max(adj[order[i]], adj[order[i - 1]])
    return [float(x) for x in adj]


def benjamini_hochberg(p_values: list[float]) -> list[float]:
    """Benjamini-Hochberg adjusted q-values (controls false discovery rate)."""
    m = len(p_values)
    p_arr = np.asarray(p_values, dtype=float)
    order = np.argsort(p_arr)
    adj = np.empty(m, dtype=float)
    for rank, idx in enumerate(order, start=1):
        adj[idx] = min(1.0, (m / rank) * p_arr[idx])
    for i in range(m - 2, -1, -1):
        adj[order[i]] = min(adj[order[i]], adj[order[i + 1]])
    return [float(x) for x in adj]


def cluster_ratio_diff_ci(df_fd: pd.DataFrame, df_ct: pd.DataFrame, col: str, alpha: float = 0.05) -> dict:
    """User-clustered delta-method SE & 95% CI for order-level mean ratios sum(y)/sum(orders)."""
    def _stats(df_g: pd.DataFrame):
        ug = df_g.groupby("customer_id")[col].agg(["sum", "count"])
        y = ug["sum"].to_numpy(dtype=float)
        m = ug["count"].to_numpy(dtype=float)
        mean_r = float(y.sum() / m.sum())
        e = y - mean_r * m
        var_r = float((len(ug) / max(len(ug) - 1, 1)) * np.sum(e ** 2) / (m.sum() ** 2))
        return mean_r, var_r, int(len(ug))

    m1, v1, k1 = _stats(df_fd)
    m2, v2, k2 = _stats(df_ct)
    diff = m1 - m2
    se = float(np.sqrt(v1 + v2))
    z_stat = diff / se if se > 0 else 0.0
    p_val = float(2 * stats.norm.sf(abs(z_stat)))
    z_crit = stats.norm.ppf(1 - alpha / 2)
    return {
        "mean_fd": m1,
        "mean_ctrl": m2,
        "diff": float(diff),
        "se_clustered": se,
        "ci_low_clustered": float(diff - z_crit * se),
        "ci_high_clustered": float(diff + z_crit * se),
        "p_value_clustered": p_val,
        "n_clusters_fd": k1,
        "n_clusters_ctrl": k2,
    }


def analyze_unit_economics(deliv: pd.DataFrame, sn: pd.DataFrame, dq: dict) -> dict:
    import sys
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from src.metrics import compute_margin_summary

    post = deliv[deliv["is_post_launch"] == 1].copy()
    gm_rate = float(dq["cost_sheet"]["gross_margin_on_goods"])
    store_cost_val = float(dq["cost_sheet"]["night_store_cost_per_store_per_night_inr"])

    def summarize(df_sub: pd.DataFrame, sn_sub: pd.DataFrame | None = None, fixed_scale: float = 1.0) -> dict:
        if sn_sub is None:
            empty_sn = sn.iloc[0:0]
            return compute_margin_summary(df_sub, empty_sn, include_fixed_night_store_cost=False, gm_rate=gm_rate)
        s = compute_margin_summary(
            df_sub, sn_sub, include_fixed_night_store_cost=True, gm_rate=gm_rate, fixed_cost_scale=fixed_scale
        )
        # Keep backwards-compatible key alias alongside explicit terminology
        s["store_cost_total"] = s["fixed_night_store_cost_total"]
        return s

    # Overall Night vs Day (Night pulls ALL rows of store_nights directly — zero-order safe!)
    by_daypart = {
        "Night": summarize(post[post["is_night"] == 1], sn),
        "Day": summarize(post[post["is_night"] == 0], None),
    }

    # By hour band
    by_hour_band = []
    for hb in BAND_ORDER:
        sub = post[post["hour_band"] == hb]
        row = {"hour_band": hb, **summarize(sub, sn if hb == "Night (00-04)" else None)}
        by_hour_band.append(row)

    # By individual hour (all 22 active hours)
    n_post_night = int((post["is_night"] == 1).sum())
    by_hour = []
    for h in sorted(post["hour"].unique()):
        sub = post[post["hour"] == h]
        if h < 4 and n_post_night > 0:
            # Attribute fixed store-night cost proportionally across hours 00-03 by order share
            by_hour.append({"hour": int(h), **summarize(sub, sn, fixed_scale=len(sub) / n_post_night)})
        else:
            by_hour.append({"hour": int(h), **summarize(sub, None)})

    # By city (Night and Day)
    by_city_night = []
    by_city_day = []
    ce = pd.read_parquet(DATA_DIR / "customers_exp.parquet")
    city_user_totals = ce.groupby("city").size().to_dict()
    city_ctrl_users = ce[ce["experiment_group"] == "control"].groupby("city").size().to_dict()

    for c in CITY_ORDER:
        sn_c = sn[sn["city"] == c]
        n_sn_c = int(len(sn_c))
        sub_n = post[(post["city"] == c) & (post["is_night"] == 1)]
        sub_d = post[(post["city"] == c) & (post["is_night"] == 0)]
        rn = {
            "city": c,
            "store_nights": n_sn_c,
            "orders_per_store_night": float(len(sub_n) / n_sn_c) if n_sn_c else 0.0,
            **summarize(sub_n, sn_c),
        }
        rn["breakeven_orders_per_sn"] = float(store_cost_val / rn["var_cm_per_order"]) if rn["var_cm_per_order"] and rn["var_cm_per_order"] > 0 else None
        rn["gap_to_breakeven_orders_per_sn"] = float(rn["breakeven_orders_per_sn"] - rn["orders_per_store_night"]) if rn["breakeven_orders_per_sn"] else None
        # Add city-level unbiased RCT counterfactual under Rs 25 control-arm pricing!
        sub_ctrl_c = sub_n[sub_n["experiment_group"] == "control"]
        scale_c = city_user_totals[c] / city_ctrl_users[c]
        cf_ord_c = float(len(sub_ctrl_c) * scale_c)
        cf_vcm_c = float(sub_ctrl_c["cm_before_store"].sum() * scale_c)
        cf_fix_c = float(sn_c["night_store_cost"].sum())
        cf_cm_c = cf_vcm_c - cf_fix_c
        rn["ctrl_cf_8w_orders"] = cf_ord_c
        rn["ctrl_cf_8w_var_cm"] = cf_vcm_c
        rn["ctrl_cf_8w_cm"] = cf_cm_c
        rn["ctrl_cf_cm_per_order"] = float(cf_cm_c / cf_ord_c) if cf_ord_c > 0 else None
        rn["ctrl_cf_orders_per_sn"] = float(cf_ord_c / n_sn_c) if n_sn_c else 0.0
        by_city_night.append(rn)
        by_city_day.append({"city": c, **summarize(sub_d, None)})

    # Night by city x experiment_group (to show fee impact on breakeven!)
    by_city_exp_night = []
    for c in CITY_ORDER:
        for grp in ["control", "free_delivery"]:
            sub = post[(post["city"] == c) & (post["is_night"] == 1) & (post["experiment_group"] == grp)]
            s = summarize(sub, None)
            s["breakeven_orders_per_sn"] = float(store_cost_val / s["var_cm_per_order"]) if s["var_cm_per_order"] and s["var_cm_per_order"] > 0 else None
            by_city_exp_night.append({"city": c, "experiment_group": grp, **s})

    # Overall night by experiment group (variable CM & implied breakeven!)
    night_by_exp = {}
    for grp in ["control", "free_delivery"]:
        sub = post[(post["is_night"] == 1) & (post["experiment_group"] == grp)]
        s = summarize(sub, None)
        s["breakeven_orders_per_sn"] = float(store_cost_val / s["var_cm_per_order"])
        night_by_exp[grp] = s

    # By store (16 night-enabled stores) — pulls each store's full store_nights slice!
    by_store_night = []
    for sid, sn_s in sn.groupby("store_id"):
        city = str(sn_s["city"].iloc[0])
        sub = post[(post["store_id"] == sid) & (post["is_night"] == 1)]
        n_sn_s = int(len(sn_s))
        by_store_night.append({
            "store_id": sid,
            "city": city,
            "store_nights": n_sn_s,
            "orders_per_store_night": float(len(sub) / n_sn_s) if n_sn_s else 0.0,
            **summarize(sub, sn_s),
        })

    # Night by week (Weeks 9-16) — pulls each week's full store_nights slice!
    by_week_night = []
    for w in range(9, 17):
        sn_w = sn[sn["week"] == w]
        sub = post[(post["week"] == w) & (post["is_night"] == 1)]
        by_week_night.append({"week": int(w), **summarize(sub, sn_w)})

    # Empirical scenario simulations (clearly tagged observed vs counterfactual!)
    scenarios = []
    def add_scenario(name: str, cities: list[str], mode: str, desc: str, basis: str):
        tot_orders = 0.0
        tot_var_cm = 0.0
        tot_fixed = 0.0
        for c in cities:
            sc_c = float(sn.loc[sn["city"] == c, "night_store_cost"].sum())
            tot_fixed += sc_c
            if mode == "status_quo":
                sub = post[(post["city"] == c) & (post["is_night"] == 1)]
                tot_orders += len(sub)
                tot_var_cm += sub["cm_before_store"].sum()
            elif mode == "charge_25_all":
                sub_ctrl = post[(post["city"] == c) & (post["is_night"] == 1) & (post["experiment_group"] == "control")]
                scale = city_user_totals[c] / city_ctrl_users[c]
                tot_orders += len(sub_ctrl) * scale
                tot_var_cm += sub_ctrl["cm_before_store"].sum() * scale
            elif mode == "charge_25_drop_promo":
                sub_ctrl = post[(post["city"] == c) & (post["is_night"] == 1) & (post["experiment_group"] == "control")]
                scale = city_user_totals[c] / city_ctrl_users[c]
                disc_saved = sub_ctrl["discount"].sum() * (1 - gm_rate) * scale
                tot_orders += len(sub_ctrl) * scale
                tot_var_cm += sub_ctrl["cm_before_store"].sum() * scale + disc_saved
            elif mode == "charge_25_3stores":
                sub_ctrl = post[(post["city"] == c) & (post["is_night"] == 1) & (post["experiment_group"] == "control")]
                scale = city_user_totals[c] / city_ctrl_users[c]
                tot_orders += len(sub_ctrl) * scale
                tot_var_cm += sub_ctrl["cm_before_store"].sum() * scale
                tot_fixed = tot_fixed - sc_c + sc_c * 0.75  # 3 of 4 stores open at night
        cm = tot_var_cm - tot_fixed
        scenarios.append({
            "scenario": name,
            "basis": basis,
            "description": desc,
            "cities": ", ".join(cities),
            "est_8w_orders": float(tot_orders),
            "est_8w_var_cm": float(tot_var_cm),
            "est_8w_fixed_store_cost": float(tot_fixed),
            "est_8w_cm": float(cm),
            "est_cm_per_order": float(cm / tot_orders) if tot_orders > 0 else 0.0,
            "annualized_cm_lakhs": float(cm * (52 / 8) / 1e5),
        })

    add_scenario("Status Quo (4 cities, 50% free del.)", CITY_ORDER, "status_quo", "Actual observed Weeks 9-16 P&L", "Observed")
    add_scenario("Charge Rs 25 (all 4 cities)", CITY_ORDER, "charge_25_all", "End free-delivery waiver using control-arm RCT counterfactual", "RCT Counterfactual")
    add_scenario("Pause GGN & HYD (keep BLR + MUM)", ["Bengaluru", "Mumbai"], "status_quo", "Assumes GGN/HYD night shift fixed costs are fully avoidable", "Simulated")
    add_scenario("BLR + MUM, Charge Rs 25", ["Bengaluru", "Mumbai"], "charge_25_all", "End free delivery + pause GGN/HYD (BLR +Rs 75.4k, MUM -Rs 6.1k)", "RCT Counterfactual")
    add_scenario("BLR + MUM, Charge Rs 25, No NIGHT15", ["Bengaluru", "Mumbai"], "charge_25_drop_promo", "Also sunset NIGHT15 promo (assumes flat volume; upper-bound sensitivity)", "Sensitivity")
    add_scenario("BLR + MUM, Rs 25, Consolidate 3 stores/city", ["Bengaluru", "Mumbai"], "charge_25_3stores", "Run 3/4 stores at night per metro (assumes no SLA/demand loss)", "Sensitivity")

    # Naive vs linked refund comparison (for M7/DQ story)
    ref_all = pd.read_parquet(DATA_DIR / "orders_clean_all.parquet")
    ref_post_naive = ref_all[(ref_all["status"] == "REFUNDED") & (ref_all["is_post_launch"] == 1)]
    naive_night_ref = float(-ref_post_naive.loc[ref_post_naive["is_night"] == 1, "gmv"].sum())
    naive_day_ref = float(-ref_post_naive.loc[ref_post_naive["is_night"] == 0, "gmv"].sum())
    refund_trap = {
        "night_linked_pct": by_daypart["Night"]["refund_rate_pct"],
        "night_naive_pct": float(100.0 * naive_night_ref / by_daypart["Night"]["gmv_total"]),
        "day_linked_pct": by_daypart["Day"]["refund_rate_pct"],
        "day_naive_pct": float(100.0 * naive_day_ref / by_daypart["Day"]["gmv_total"]),
    }

    return {
        "by_daypart": by_daypart,
        "by_hour_band": by_hour_band,
        "by_hour": by_hour,
        "by_city_night": by_city_night,
        "by_city_day": by_city_day,
        "by_city_exp_night": by_city_exp_night,
        "night_by_exp": night_by_exp,
        "by_store_night": by_store_night,
        "by_week_night": by_week_night,
        "scenarios": scenarios,
        "refund_trap": refund_trap,
    }


def analyze_experiment(deliv: pd.DataFrame, ce: pd.DataFrame, sn: pd.DataFrame, dq: dict) -> dict:
    post = deliv[deliv["is_post_launch"] == 1].copy()
    pre = deliv[deliv["is_post_launch"] == 0].copy()
    post_night = post[post["is_night"] == 1].copy()
    post_day = post[post["is_night"] == 0].copy()

    # 1. Randomization & balance checks
    n_fd = int((ce["experiment_group"] == "free_delivery").sum())
    n_ctrl = int((ce["experiment_group"] == "control").sum())
    chi2_srm, p_srm = stats.chisquare([n_fd, n_ctrl], [len(ce) / 2, len(ce) / 2])

    ct_city = pd.crosstab(ce["city"], ce["experiment_group"])
    chi2_city, p_city, _, _ = stats.chi2_contingency(ct_city)

    # Signup date balance (days since min signup)
    ce = ce.copy()
    ce["signup_dt"] = pd.to_datetime(ce["signup_date"])
    min_su = ce["signup_dt"].min()
    ce["signup_days"] = (ce["signup_dt"] - min_su).dt.days
    signup_bal = welch_diff_ci(
        ce.loc[ce["experiment_group"] == "free_delivery", "signup_days"].to_numpy(),
        ce.loc[ce["experiment_group"] == "control", "signup_days"].to_numpy(),
    )

    # Pre-launch A/A balance (weeks 1-8)
    pre_u = pre.groupby("customer_id", as_index=False).agg(
        pre_orders=("order_id", "count"),
        pre_gmv=("gmv", "sum"),
        pre_cm=("cm_before_store", "sum"),
        pre_disc=("discount", "sum"),
        pre_refund=("refund_gmv", "sum"),
    )
    ce_pre = ce.merge(pre_u, on="customer_id", how="left").fillna(
        {"pre_orders": 0, "pre_gmv": 0.0, "pre_cm": 0.0, "pre_disc": 0.0, "pre_refund": 0.0}
    )
    ce_pre["pre_active"] = (ce_pre["pre_orders"] > 0).astype(int)

    pre_balance = {}
    for col in ["pre_active", "pre_orders", "pre_gmv", "pre_cm", "pre_disc", "pre_refund"]:
        pre_balance[col] = welch_diff_ci(
            ce_pre.loc[ce_pre["experiment_group"] == "free_delivery", col].to_numpy(),
            ce_pre.loc[ce_pre["experiment_group"] == "control", col].to_numpy(),
        )

    # 2. User-level post-launch outcomes (ITT on ALL 42,000 assigned users!)
    pn_u = post_night.groupby("customer_id", as_index=False).agg(
        night_orders=("order_id", "count"),
        night_gmv=("gmv", "sum"),
        night_net_gmv=("net_gmv", "sum"),
        night_fee=("delivery_fee", "sum"),
        night_disc=("discount", "sum"),
        night_var_cm=("cm_before_store", "sum"),
        night_cm_full=("contribution_margin", "sum"),
    )
    pd_u = post_day.groupby("customer_id", as_index=False).agg(
        day_orders=("order_id", "count"),
        day_gmv=("gmv", "sum"),
        day_var_cm=("cm_before_store", "sum"),
    )
    users = ce.merge(pn_u, on="customer_id", how="left").merge(pd_u, on="customer_id", how="left")
    fill_cols = ["night_orders", "night_gmv", "night_net_gmv", "night_fee", "night_disc",
                 "night_var_cm", "night_cm_full", "day_orders", "day_gmv", "day_var_cm"]
    users[fill_cols] = users[fill_cols].fillna(0.0)
    users["night_converted"] = (users["night_orders"] >= 1).astype(int)
    users["night_repeat_among_all"] = (users["night_orders"] >= 2).astype(int)
    users["total_orders"] = users["night_orders"] + users["day_orders"]
    users["total_var_cm"] = users["night_var_cm"] + users["day_var_cm"]
    users["total_gmv"] = users["night_gmv"] + users["day_gmv"]

    fd_u = users[users["experiment_group"] == "free_delivery"]
    ct_u = users[users["experiment_group"] == "control"]

    # Primary & secondary ITT metrics
    itt = {
        "night_conversion": prop_diff_ci(int(fd_u["night_converted"].sum()), n_fd, int(ct_u["night_converted"].sum()), n_ctrl),
        "night_orders_per_user": welch_diff_ci(fd_u["night_orders"].to_numpy(), ct_u["night_orders"].to_numpy()),
        "night_repeat_among_all": prop_diff_ci(int(fd_u["night_repeat_among_all"].sum()), n_fd, int(ct_u["night_repeat_among_all"].sum()), n_ctrl),
        "night_gmv_per_user": welch_diff_ci(fd_u["night_gmv"].to_numpy(), ct_u["night_gmv"].to_numpy()),
        "night_var_cm_per_user": welch_diff_ci(fd_u["night_var_cm"].to_numpy(), ct_u["night_var_cm"].to_numpy()),
        "night_cm_full_per_user": welch_diff_ci(fd_u["night_cm_full"].to_numpy(), ct_u["night_cm_full"].to_numpy()),
        "day_orders_per_user": welch_diff_ci(fd_u["day_orders"].to_numpy(), ct_u["day_orders"].to_numpy()),
        "day_gmv_per_user": welch_diff_ci(fd_u["day_gmv"].to_numpy(), ct_u["day_gmv"].to_numpy()),
        "day_var_cm_per_user": welch_diff_ci(fd_u["day_var_cm"].to_numpy(), ct_u["day_var_cm"].to_numpy()),
        "total_orders_per_user": welch_diff_ci(fd_u["total_orders"].to_numpy(), ct_u["total_orders"].to_numpy()),
        "total_var_cm_per_user": welch_diff_ci(fd_u["total_var_cm"].to_numpy(), ct_u["total_var_cm"].to_numpy()),
    }

    # Conditional (among night converters) metrics — careful to note selection bias!
    conv_fd = fd_u[fd_u["night_converted"] == 1]
    conv_ct = ct_u[ct_u["night_converted"] == 1]
    conditional = {
        "frequency_among_converters": welch_diff_ci(conv_fd["night_orders"].to_numpy(), conv_ct["night_orders"].to_numpy()),
        "repeat_rate_among_converters": prop_diff_ci(
            int((conv_fd["night_orders"] >= 2).sum()), len(conv_fd),
            int((conv_ct["night_orders"] >= 2).sum()), len(conv_ct),
        ),
    }

    # Order-level AOV, margin/order, discount, on-time, refund (note potential selection into ordering!)
    pn_fd = post_night[post_night["experiment_group"] == "free_delivery"]
    pn_ct = post_night[post_night["experiment_group"] == "control"]
    order_level = {
        "aov_gmv": {**welch_diff_ci(pn_fd["gmv"].to_numpy(), pn_ct["gmv"].to_numpy()), **cluster_ratio_diff_ci(pn_fd, pn_ct, "gmv")},
        "var_cm_per_order": {**welch_diff_ci(pn_fd["cm_before_store"].to_numpy(), pn_ct["cm_before_store"].to_numpy()), **cluster_ratio_diff_ci(pn_fd, pn_ct, "cm_before_store")},
        "net_rev_per_order": {**welch_diff_ci(pn_fd["net_revenue"].to_numpy(), pn_ct["net_revenue"].to_numpy()), **cluster_ratio_diff_ci(pn_fd, pn_ct, "net_revenue")},
        "discount_per_order": {**welch_diff_ci(pn_fd["discount"].to_numpy(), pn_ct["discount"].to_numpy()), **cluster_ratio_diff_ci(pn_fd, pn_ct, "discount")},
        "refund_rate_order_level": {**prop_diff_ci(int(pn_fd["is_refunded"].sum()), len(pn_fd), int(pn_ct["is_refunded"].sum()), len(pn_ct)), **cluster_ratio_diff_ci(pn_fd, pn_ct, "is_refunded")},
        "on_time_rate": {**prop_diff_ci(int(pn_fd["is_on_time"].sum()), len(pn_fd), int(pn_ct["is_on_time"].sum()), len(pn_ct)), **cluster_ratio_diff_ci(pn_fd, pn_ct, "is_on_time")},
    }

    # 3. Heterogeneity by city
    by_city = []
    for c in CITY_ORDER:
        uc = users[users["city"] == c]
        uf = uc[uc["experiment_group"] == "free_delivery"]
        ut = uc[uc["experiment_group"] == "control"]
        ord_res = welch_diff_ci(uf["night_orders"].to_numpy(), ut["night_orders"].to_numpy())
        vcm_res = welch_diff_ci(uf["night_var_cm"].to_numpy(), ut["night_var_cm"].to_numpy())
        conv_res = prop_diff_ci(int(uf["night_converted"].sum()), len(uf), int(ut["night_converted"].sum()), len(ut))
        day_res = welch_diff_ci(uf["day_orders"].to_numpy(), ut["day_orders"].to_numpy())
        by_city.append({
            "city": c,
            "n_fd": int(len(uf)),
            "n_ctrl": int(len(ut)),
            "night_orders_fd": ord_res["mean_fd"],
            "night_orders_ctrl": ord_res["mean_ctrl"],
            "lift_pct": ord_res["lift_pct"],
            "ci_low": ord_res["ci_low"],
            "ci_high": ord_res["ci_high"],
            "p_value": ord_res["p_value"],
            "conv_fd_pct": conv_res["p_fd"] * 100.0,
            "conv_ctrl_pct": conv_res["p_ctrl"] * 100.0,
            "conv_diff_pp": conv_res["diff_pp"],
            "night_vcm_diff": vcm_res["diff"],
            "night_vcm_p": vcm_res["p_value"],
            "day_orders_diff": day_res["diff"],
            "day_orders_lift_pct": day_res["lift_pct"],
            "day_orders_p": day_res["p_value"],
        })

    # Holm-Bonferroni & Bonferroni adjustment across the 4 city comparisons
    city_night_holm = holm_bonferroni([r["p_value"] for r in by_city])
    city_day_holm = holm_bonferroni([r["day_orders_p"] for r in by_city])
    for r, ph_n, ph_d in zip(by_city, city_night_holm, city_day_holm):
        r["p_value_holm"] = ph_n
        r["p_value_bonf"] = min(1.0, r["p_value"] * len(by_city))
        r["day_orders_p_holm"] = ph_d
        r["day_orders_p_bonf"] = min(1.0, r["day_orders_p"] * len(by_city))

    # 4. Weekly novelty effect analysis (Weeks 9 through 16!)
    weekly = []
    for w in range(9, 17):
        pw = post_night[post_night["week"] == w]
        cnt_u = pw.groupby("customer_id").size().rename("w_orders")
        uw = ce[["customer_id", "experiment_group"]].merge(cnt_u, on="customer_id", how="left").fillna({"w_orders": 0})
        a = uw.loc[uw["experiment_group"] == "free_delivery", "w_orders"].to_numpy()
        b = uw.loc[uw["experiment_group"] == "control", "w_orders"].to_numpy()
        res = welch_diff_ci(a, b)
        # Also weekly AOV & conversion
        conv_w = prop_diff_ci(int((a > 0).sum()), len(a), int((b > 0).sum()), len(b))
        aov_fd = float(pw.loc[pw["experiment_group"] == "free_delivery", "gmv"].mean())
        aov_ct = float(pw.loc[pw["experiment_group"] == "control", "gmv"].mean())
        weekly.append({
            "week": int(w),
            "week_since_launch": int(w - 8),
            "orders_fd": int(a.sum()),
            "orders_ctrl": int(b.sum()),
            "orders_per_user_fd": res["mean_fd"],
            "orders_per_user_ctrl": res["mean_ctrl"],
            "diff": res["diff"],
            "ci_low": res["ci_low"],
            "ci_high": res["ci_high"],
            "lift_pct": res["lift_pct"],
            "p_value": res["p_value"],
            "conv_fd_pct": conv_w["p_fd"] * 100.0,
            "conv_ctrl_pct": conv_w["p_ctrl"] * 100.0,
            "aov_fd": aov_fd,
            "aov_ctrl": aov_ct,
        })

    # Holm-Bonferroni, Benjamini-Hochberg (FDR), & Bonferroni adjustments across 8 exploratory weekly tests
    wk_raw = [r["p_value"] for r in weekly]
    wk_holm = holm_bonferroni(wk_raw)
    wk_bh = benjamini_hochberg(wk_raw)
    for r, ph, pbh in zip(weekly, wk_holm, wk_bh):
        r["outcome_type"] = "Exploratory weekly comparison"
        r["p_value_holm"] = ph
        r["p_value_bh"] = pbh
        r["p_value_bonf"] = min(1.0, r["p_value"] * len(weekly))
        r["sig_holm_05"] = bool(ph < 0.05)
        r["sig_bh_05"] = bool(pbh < 0.05)

    # Formal novelty test: Early (Weeks 9-10) vs Late (Weeks 13-16) lift, AND Week 9 vs Week 16 linear slope on lift!
    wk_df = pd.DataFrame(weekly)
    slope_lift, intercept_lift, r_lift, p_lift, se_lift = stats.linregress(wk_df["week_since_launch"], wk_df["lift_pct"])
    slope_diff, _, _, p_diff_slope, se_diff_slope = stats.linregress(wk_df["week_since_launch"], wk_df["diff"])

    # Direct user-level paired DiD: (w9_10 - w15_16) treatment vs control
    early_u = post_night[post_night["week"].isin([9, 10])].groupby("customer_id").size().rename("early") / 2.0
    late_u = post_night[post_night["week"].isin([13, 14, 15, 16])].groupby("customer_id").size().rename("late") / 4.0
    ud = ce[["customer_id", "experiment_group"]].merge(early_u, on="customer_id", how="left").merge(late_u, on="customer_id", how="left").fillna(0.0)
    ud["decay"] = ud["early"] - ud["late"]
    decay_test = welch_diff_ci(
        ud.loc[ud["experiment_group"] == "free_delivery", "decay"].to_numpy(),
        ud.loc[ud["experiment_group"] == "control", "decay"].to_numpy(),
    )
    # Also check exact Week 9-11 vs Week 12-16
    w9_10_fd = wk_df.loc[wk_df["week"].isin([9, 10]), "lift_pct"].mean()
    w13_16_fd = wk_df.loc[wk_df["week"].isin([13, 14, 15, 16]), "lift_pct"].mean()

    novelty = {
        "lift_slope_pp_per_week": float(slope_lift),
        "lift_slope_se": float(se_lift),
        "lift_slope_p_value": float(p_lift),
        "lift_slope_r2": float(r_lift ** 2),
        "diff_slope_orders_per_user_per_week": float(slope_diff),
        "diff_slope_p_value": float(p_diff_slope),
        "early_w9_10_avg_lift_pct": float(w9_10_fd),
        "late_w13_16_avg_lift_pct": float(w13_16_fd),
        "early_minus_late_decay_did": decay_test,
    }

    # Check if experiment had ANY interference (SUTVA) risk note — e.g. same rider pool, on-time impact
    # Check NIGHT15 usage by experiment group (confounding/interaction check!)
    promo_ct = pd.crosstab(post_night["experiment_group"], post_night["promo_code"].fillna("NONE"), normalize="index") * 100.0
    promo_share = {g: {k: float(v) for k, v in promo_ct.loc[g].items()} for g in promo_ct.index}

    return {
        "randomization": {
            "n_fd": n_fd,
            "n_ctrl": n_ctrl,
            "srm_chi2": float(chi2_srm),
            "srm_p": float(p_srm),
            "city_chi2": float(chi2_city),
            "city_p": float(p_city),
            "city_table": {c: {"control": int(ct_city.loc[c, "control"]), "free_delivery": int(ct_city.loc[c, "free_delivery"])} for c in CITY_ORDER},
            "signup_balance": signup_bal,
            "pre_launch_balance": pre_balance,
        },
        "itt": itt,
        "conditional": conditional,
        "order_level": order_level,
        "by_city": by_city,
        "weekly": weekly,
        "novelty": novelty,
        "promo_share_pct": promo_share,
    }


def analyze_bonus_halo(deliv: pd.DataFrame, ce: pd.DataFrame) -> dict:
    """Bonus 1: Do night users order more during the day too? (Both observational DiD and causal RCT!)"""
    pre_day = deliv[(deliv["is_post_launch"] == 0) & (deliv["is_night"] == 0)]
    post_day = deliv[(deliv["is_post_launch"] == 1) & (deliv["is_night"] == 0)]
    post_night = deliv[(deliv["is_post_launch"] == 1) & (deliv["is_night"] == 1)]

    pre_d_u = pre_day.groupby("customer_id").agg(pre_day_orders=("order_id", "count"), pre_day_gmv=("gmv", "sum"))
    post_d_u = post_day.groupby("customer_id").agg(post_day_orders=("order_id", "count"), post_day_gmv=("gmv", "sum"))
    post_n_u = post_night.groupby("customer_id").agg(post_night_orders=("order_id", "count"))

    u = ce[["customer_id", "city", "experiment_group"]].merge(pre_d_u, on="customer_id", how="left") \
        .merge(post_d_u, on="customer_id", how="left") \
        .merge(post_n_u, on="customer_id", how="left").fillna(0.0)
    u["is_night_user"] = (u["post_night_orders"] >= 1).astype(int)
    u["delta_day_orders"] = u["post_day_orders"] - u["pre_day_orders"]
    u["delta_day_gmv"] = u["post_day_gmv"] - u["pre_day_gmv"]

    # Observational comparison (naive — confounded by baseline engagement!)
    nu = u[u["is_night_user"] == 1]
    non_nu = u[u["is_night_user"] == 0]
    naive_post = welch_diff_ci(nu["post_day_orders"].to_numpy(), non_nu["post_day_orders"].to_numpy())
    naive_pre = welch_diff_ci(nu["pre_day_orders"].to_numpy(), non_nu["pre_day_orders"].to_numpy())
    # Observational DiD: (post_day - pre_day) for night users vs non-night users
    obs_did_orders = welch_diff_ci(nu["delta_day_orders"].to_numpy(), non_nu["delta_day_orders"].to_numpy())
    obs_did_gmv = welch_diff_ci(nu["delta_day_gmv"].to_numpy(), non_nu["delta_day_gmv"].to_numpy())

    # Causal RCT test: free_delivery induces +14.86% more night orders. Does it spill over to DAY orders?
    fd = u[u["experiment_group"] == "free_delivery"]
    ct = u[u["experiment_group"] == "control"]
    rct_post_day = welch_diff_ci(fd["post_day_orders"].to_numpy(), ct["post_day_orders"].to_numpy())
    rct_did_day = welch_diff_ci(fd["delta_day_orders"].to_numpy(), ct["delta_day_orders"].to_numpy())
    rct_post_day_gmv = welch_diff_ci(fd["post_day_gmv"].to_numpy(), ct["post_day_gmv"].to_numpy())

    # Weekly day orders per user by experiment group (check if day lift grows over time = habit!)
    wk_day = []
    for w in range(1, 17):
        dw = deliv[(deliv["week"] == w) & (deliv["is_night"] == 0)].groupby("customer_id").size().rename("o")
        uw = ce[["customer_id", "experiment_group"]].merge(dw, on="customer_id", how="left").fillna({"o": 0})
        r = welch_diff_ci(
            uw.loc[uw["experiment_group"] == "free_delivery", "o"].to_numpy(),
            uw.loc[uw["experiment_group"] == "control", "o"].to_numpy(),
        )
        wk_day.append({"week": int(w), "is_post": int(w >= 9), **r})

    # Repeat vs single night user DiD
    u["night_bucket"] = np.where(u["post_night_orders"] == 0, "0 (Day-only)",
                        np.where(u["post_night_orders"] == 1, "1 night order", "2+ night orders"))
    buckets = []
    for b in ["0 (Day-only)", "1 night order", "2+ night orders"]:
        sb = u[u["night_bucket"] == b]
        buckets.append({
            "bucket": b,
            "users": int(len(sb)),
            "pre_day_orders_per_user": float(sb["pre_day_orders"].mean()),
            "post_day_orders_per_user": float(sb["post_day_orders"].mean()),
            "delta_day_orders_per_user": float(sb["delta_day_orders"].mean()),
            "delta_pct": float(100.0 * sb["delta_day_orders"].mean() / sb["pre_day_orders"].mean()) if sb["pre_day_orders"].mean() > 0 else 0.0,
        })

    return {
        "n_night_users": int(len(nu)),
        "n_day_only_users": int(len(non_nu)),
        "naive_pre_day_orders": naive_pre,
        "naive_post_day_orders": naive_post,
        "obs_did_day_orders": obs_did_orders,
        "obs_did_day_gmv": obs_did_gmv,
        "rct_post_day_orders": rct_post_day,
        "rct_did_day_orders": rct_did_day,
        "rct_post_day_gmv": rct_post_day_gmv,
        "buckets": buckets,
        "weekly_day_rct": wk_day,
    }


def analyze_bonus_forecast(deliv: pd.DataFrame, sn: pd.DataFrame, dq: dict) -> tuple[dict, pd.DataFrame]:
    """Bonus 2: 4-week night demand forecast (Weeks 17-20: Nov 23 - Dec 20, 2026) with backtest & PIs."""
    pn = deliv[(deliv["is_post_launch"] == 1) & (deliv["is_night"] == 1)].copy()
    dates_hist = pd.date_range("2026-09-28", "2026-11-22", freq="D")
    dates_fcst = pd.date_range("2026-11-23", "2026-12-20", freq="D")  # 28 days = Weeks 17-20

    daily_city = pn.groupby(["order_date", "city"]).size().unstack(fill_value=0)
    daily_city.index = pd.to_datetime(daily_city.index)
    daily_city = daily_city.reindex(dates_hist, fill_value=0)[CITY_ORDER]
    daily_total = daily_city.sum(axis=1)

    def make_features(dt_idx: pd.DatetimeIndex, t0: pd.Timestamp) -> np.ndarray:
        t = (dt_idx - t0).days.to_numpy(dtype=float)
        # Damped / log trend captures launch decay flattening cleanly without exploding negative!
        log_t = np.log1p(t)
        dow = dt_idx.dayofweek.to_numpy()
        dow_oh = np.column_stack([(dow == d).astype(float) for d in range(1, 7)])
        return np.column_stack([log_t, dow_oh])

    t0 = dates_hist[0]

    # Backtest on last 14 days (Weeks 15-16) comparing 3 models:
    # 1. Seasonal Naive (last 14 days same DOW mean)
    # 2. Moving Average (14-day mean)
    # 3. Ridge regression with log(1+t) decay + day-of-week dummies
    train_idx = dates_hist[:-14]
    val_idx = dates_hist[-14:]
    y_train = daily_total.loc[train_idx].to_numpy(dtype=float)
    y_val = daily_total.loc[val_idx].to_numpy(dtype=float)

    ma_pred = np.full(14, y_train[-14:].mean())
    dow_means = pd.Series(y_train, index=train_idx).groupby(train_idx.dayofweek).mean()
    snaive_pred = np.array([dow_means[d] for d in val_idx.dayofweek])

    reg_bt = Ridge(alpha=1.0).fit(make_features(train_idx, t0), y_train)
    ridge_pred = reg_bt.predict(make_features(val_idx, t0))

    def metrics(y_true, y_hat):
        mae = float(np.mean(np.abs(y_true - y_hat)))
        rmse = float(np.sqrt(np.mean((y_true - y_hat) ** 2)))
        mape = float(np.mean(np.abs((y_true - y_hat) / y_true)) * 100.0)
        return {"mae": mae, "rmse": rmse, "mape_pct": mape}

    backtest = {
        "moving_avg_14d": metrics(y_val, ma_pred),
        "dow_naive": metrics(y_val, snaive_pred),
        "ridge_log_trend_dow": metrics(y_val, ridge_pred),
    }

    # Fit final model per city on all 56 historical days using Ridge(log trend + DOW)
    fcst_rows = []
    city_summaries = []
    X_all = make_features(dates_hist, t0)
    X_fut = make_features(dates_fcst, t0)

    # Derive night-enabled store counts per city dynamically from store_nights
    stores_per_city = sn.groupby("city")["store_id"].nunique().to_dict()
    unit_store_cost = float(dq["cost_sheet"]["night_store_cost_per_store_per_night_inr"])
    for c in CITY_ORDER:
        n_st_c = int(stores_per_city[c])
        store_cost_day = unit_store_cost * n_st_c
        yc = daily_city[c].to_numpy(dtype=float)
        mod = Ridge(alpha=1.0).fit(X_all, yc)
        fit_c = mod.predict(X_all)
        resid_std = float(np.std(yc - fit_c, ddof=8))
        pred_c = np.clip(mod.predict(X_fut), 0, None)
        # 95% PI widens gently with horizon uncertainty
        h_scale = np.sqrt(1.0 + np.linspace(0.05, 0.35, len(dates_fcst)))
        lo_c = np.clip(pred_c - 1.96 * resid_std * h_scale, 0, None)
        hi_c = pred_c + 1.96 * resid_std * h_scale

        vcm_c = float(pn.loc[pn["city"] == c, "cm_before_store"].mean())
        for d, p, lo, hi in zip(dates_fcst, pred_c, lo_c, hi_c):
            fcst_rows.append({
                "order_date": d.strftime("%Y-%m-%d"),
                "week": int(((d - pd.Timestamp("2026-08-03")).days // 7) + 1),
                "city": c,
                "forecast_orders": float(p),
                "pi95_low": float(lo),
                "pi95_high": float(hi),
                "projected_cm": float(p * vcm_c - store_cost_day),
                "type": "forecast",
            })
        # Also include historical actuals for easy plotting
        for d, yv, fh in zip(dates_hist, yc, fit_c):
            fcst_rows.append({
                "order_date": d.strftime("%Y-%m-%d"),
                "week": int(((d - pd.Timestamp("2026-08-03")).days // 7) + 1),
                "city": c,
                "forecast_orders": float(yv),
                "pi95_low": float(yv),
                "pi95_high": float(yv),
                "projected_cm": float(yv * vcm_c - store_cost_day),
                "type": "actual",
            })

        city_summaries.append({
            "city": c,
            "hist_avg_daily": float(yc[-14:].mean()),
            "fcst_avg_daily": float(pred_c.mean()),
            "fcst_4w_orders": float(pred_c.sum()),
            "fcst_4w_pi95_low": float(lo_c.sum()),
            "fcst_4w_pi95_high": float(hi_c.sum()),
            "fcst_orders_per_store_night": float(pred_c.mean() / n_st_c),
            "projected_4w_cm_inr": float(pred_c.sum() * vcm_c - store_cost_day * 28),
            "var_cm_per_order": vcm_c,
        })

    fcst_df = pd.DataFrame(fcst_rows)
    fut_only = fcst_df[fcst_df["type"] == "forecast"]
    tot_mod = Ridge(alpha=1.0).fit(X_all, daily_total.to_numpy(dtype=float))
    tot_resid = float(np.std(daily_total.to_numpy(dtype=float) - tot_mod.predict(X_all), ddof=8))
    tot_pred = tot_mod.predict(X_fut)

    # Also compute total 4w forecast (sum of city models matches closely)
    summary = {
        "model_used": "Ridge Regression (log(1+t) launch-decay trend + day-of-week seasonality, alpha=1.0)",
        "train_window": "2026-09-28 to 2026-11-22 (56 days, Weeks 9-16)",
        "forecast_window": "2026-11-23 to 2026-12-20 (28 days, Weeks 17-20)",
        "backtest_window": "2026-11-09 to 2026-11-22 (14 days, Weeks 15-16)",
        "backtest": backtest,
        "total_4w_orders": float(fut_only["forecast_orders"].sum()),
        "total_daily_avg_hist_last14": float(daily_total.iloc[-14:].mean()),
        "total_daily_avg_fcst": float(tot_pred.mean()),
        "total_4w_pi95_low": float(np.sum(tot_pred - 1.96 * tot_resid * np.sqrt(1.0 + np.linspace(0.05, 0.35, 28)))),
        "total_4w_pi95_high": float(np.sum(tot_pred + 1.96 * tot_resid * np.sqrt(1.0 + np.linspace(0.05, 0.35, 28)))),
        "total_4w_projected_cm_status_quo": float(fut_only["projected_cm"].sum()),
        "weekly_totals": fut_only.groupby("week", as_index=False)[["forecast_orders", "projected_cm"]].sum().to_dict(orient="records"),
        "by_city": city_summaries,
    }
    return summary, fcst_df


def make_charts(ue: dict, exp_res: dict, halo: dict, fcst: dict, fcst_df: pd.DataFrame, dq: dict):
    # 1. Unit Economics Waterfall: Night vs Day
    fig, ax = plt.subplots(figsize=(8.6, 4.2))
    n = ue["by_daypart"]["Night"]
    d = ue["by_daypart"]["Day"]
    cats = ["Merch. Gross\nProfit (22%)", "Delivery Fee\nRevenue", "- Rider\nCost", "- Packaging\nCost", "- Fixed Night\nStore Cost", "Fully Loaded\nCM / Order"]
    night_vals = [n["gp_goods_per_order"], n["delivery_fee_per_order"], -n["rider_cost_per_order"], -n["packaging_cost_per_order"], -n["store_cost_per_order"], n["cm_per_order"]]
    day_vals = [d["gp_goods_per_order"], d["delivery_fee_per_order"], -d["rider_cost_per_order"], -d["packaging_cost_per_order"], 0.0, d["cm_per_order"]]

    x = np.arange(len(cats))
    w = 0.36
    b1 = ax.bar(x - w/2, night_vals, w, label="Night (00-04 IST)", color=[CORAL if v < 0 else INDIGO for v in night_vals], alpha=0.92, edgecolor="white")
    b2 = ax.bar(x + w/2, day_vals, w, label="Day (06-24 IST)", color=[SLATE if v < 0 else TEAL for v in day_vals], alpha=0.85, edgecolor="white")
    # Clean legend patches
    from matplotlib.patches import Patch
    ax.legend(handles=[
        Patch(facecolor=INDIGO, label="Night (00-04 IST) — rev / CM"),
        Patch(facecolor=TEAL, label="Day (06-24 IST) — rev / CM"),
        Patch(facecolor=CORAL, label="Night cost / loss"),
    ], frameon=False, loc="upper right", fontsize=8.5)
    ax.axhline(0, color=NAVY, linewidth=0.9)
    for bar_set in (b1, b2):
        for bar in bar_set:
            h = bar.get_height()
            if abs(h) < 0.01:
                continue
            va = "bottom" if h >= 0 else "top"
            off = 2 if h >= 0 else -2
            ax.annotate(f"Rs {h:.0f}", (bar.get_x() + bar.get_width()/2, h),
                        xytext=(0, off), textcoords="offset points", ha="center", va=va, fontsize=7.5, color=NAVY, fontweight="bold")
    ax.set_xticks(x)
    ax.set_xticklabels(cats, fontsize=8.5)
    ax.set_ylabel("INR per delivered order")
    ax.set_title("Unit Economics Build-Up: Night vs Day Orders (Weeks 9-16)")
    ax.set_ylim(-92, 148)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "01_unit_economics_build.png", dpi=200)
    plt.close(fig)

    # 2. City Night CM per order + Orders per store-night vs Breakeven
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.2, 3.8))
    cdf = pd.DataFrame(ue["by_city_night"]).sort_values("cm_per_order")
    colors = [CORAL if v < -20 else AMBER for v in cdf["cm_per_order"]]
    bars = ax1.barh(cdf["city"], cdf["cm_per_order"], color=colors, height=0.58)
    ax1.axvline(0, color=NAVY, linewidth=0.9)
    for b, v in zip(bars, cdf["cm_per_order"]):
        ax1.text(v - 1.5, b.get_y() + b.get_height()/2, f"Rs {v:.2f}", va="center", ha="right", color="white" if v < -20 else NAVY, fontsize=8.5, fontweight="bold")
    ax1.set_xlim(-64, 8)
    ax1.set_xlabel("Contribution Margin / Night Order (INR)")
    ax1.set_title("Night CM per Order by City")

    # Right: Orders per store-night vs breakeven line (47.2 status quo, 37.8 at Rs 25 fee)
    x2 = np.arange(len(cdf))
    ax2.barh(cdf["city"], cdf["orders_per_store_night"], color=[CITY_COLORS[c] for c in cdf["city"]], height=0.58)
    unit_sc = float(dq["cost_sheet"]["night_store_cost_per_store_per_night_inr"])
    be_sq = unit_sc / ue["by_daypart"]["Night"]["var_cm_per_order"]
    be_ctrl = unit_sc / ue["night_by_exp"]["control"]["var_cm_per_order"]
    ax2.axvline(be_sq, color=CORAL, linestyle="--", linewidth=1.6, label=f"Breakeven (current mix): {be_sq:.1f}")
    ax2.axvline(be_ctrl, color=EMERALD, linestyle=":", linewidth=1.8, label=f"Breakeven (Rs 25 fee): {be_ctrl:.1f}")
    for i, v in enumerate(cdf["orders_per_store_night"]):
        ax2.text(v + 0.8, i, f"{v:.1f}", va="center", fontsize=8.5, fontweight="bold", color=NAVY)
    ax2.set_xlim(0, 58)
    ax2.set_xlabel("Delivered Orders / Store-Night")
    ax2.set_title("Store-Night Volume vs Breakeven")
    ax2.legend(frameon=False, fontsize=8, loc="lower right")
    fig.tight_layout()
    fig.savefig(FIG_DIR / "02_city_night_economics.png", dpi=200)
    plt.close(fig)

    # 3. CM per Order by Hour (00-23 IST)
    hdf = pd.DataFrame(ue["by_hour"])
    fig, ax = plt.subplots(figsize=(8.6, 3.6))
    bar_colors = [CORAL if v < 0 else (AMBER if h in (22, 23) else TEAL) for h, v in zip(hdf["hour"], hdf["cm_per_order"])]
    ax.bar(hdf["hour"], hdf["cm_per_order"], color=bar_colors, width=0.72)
    ax.axhline(0, color=NAVY, linewidth=0.9)
    ax.axvspan(-0.5, 3.5, color=CORAL, alpha=0.07, label="Night Owl window (00-04 IST)")
    ax.set_xticks(range(0, 24))
    ax.set_xlabel("Hour of Day (IST)")
    ax.set_ylabel("Contribution Margin / Order (INR)")
    ax.set_title("Hourly Contribution Margin per Order (Post-Launch, Weeks 9-16)")
    ax.legend(frameon=False, loc="upper left", fontsize=8.5)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "03_hourly_cm.png", dpi=200)
    plt.close(fig)

    # 4. Experiment Weekly Novelty Chart
    wdf = pd.DataFrame(exp_res["weekly"])
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.4, 3.7))
    ax1.plot(wdf["week"], wdf["orders_per_user_fd"], marker="o", color=INDIGO, linewidth=2.2, label="Free Delivery (Rs 0 fee)")
    ax1.plot(wdf["week"], wdf["orders_per_user_ctrl"], marker="s", color=SLATE, linewidth=2.2, label="Control (Rs 25 fee)")
    ax1.set_xlabel("Experiment Week (W9 = Launch)")
    ax1.set_ylabel("Night Orders / Assigned User")
    ax1.set_title("Weekly Night Orders per User")
    ax1.set_xticks(wdf["week"])
    ax1.set_ylim(0.06, 0.12)
    ax1.legend(frameon=False, fontsize=8.5)

    # Lift % with CI error bars (converted from diff CI / ctrl mean)
    ci_lo_pct = (wdf["ci_low"] / wdf["orders_per_user_ctrl"]) * 100.0
    ci_hi_pct = (wdf["ci_high"] / wdf["orders_per_user_ctrl"]) * 100.0
    ax2.plot(wdf["week"], wdf["lift_pct"], marker="o", color=TEAL, linewidth=2.2, label="Weekly % Lift (95% CI)")
    ax2.fill_between(wdf["week"], ci_lo_pct, ci_hi_pct, color=TEAL, alpha=0.16)
    ax2.axhline(0, color=NAVY, linewidth=0.8)
    pooled_lift = float(exp_res["itt"]["night_orders_per_user"]["lift_pct"])
    ax2.axhline(pooled_lift, color=SLATE, linestyle="--", linewidth=1.1, label=f"8-week pooled lift (+{pooled_lift:.2f}%)")
    ax2.set_xlabel("Experiment Week (W9 = Launch)")
    ax2.set_ylabel("Free Delivery Lift vs Control (%)")
    ax2.set_title(f"Novelty Check: Lift Slope {exp_res['novelty']['lift_slope_pp_per_week']:+.2f} pp/wk (p={exp_res['novelty']['lift_slope_p_value']:.3f})")
    ax2.set_xticks(wdf["week"])
    ax2.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "04_experiment_novelty.png", dpi=200)
    plt.close(fig)

    # 5. Forecast Chart (Total daily night orders + 4-week forecast with 95% PI)
    hist_tot = fcst_df[fcst_df["type"] == "actual"].groupby("order_date", as_index=False)["forecast_orders"].sum()
    fut_tot = fcst_df[fcst_df["type"] == "forecast"].groupby("order_date", as_index=False)[["forecast_orders", "pi95_low", "pi95_high"]].sum()
    hist_tot["dt"] = pd.to_datetime(hist_tot["order_date"])
    fut_tot["dt"] = pd.to_datetime(fut_tot["order_date"])

    fig, ax = plt.subplots(figsize=(9.0, 3.7))
    ax.plot(hist_tot["dt"], hist_tot["forecast_orders"], color=NAVY, linewidth=1.8, label="Actual daily night orders (W9-W16)")
    ax.plot(fut_tot["dt"], fut_tot["forecast_orders"], color=INDIGO, linewidth=2.2, linestyle="--", label="Forecast (W17-W20)")
    ax.fill_between(fut_tot["dt"], fut_tot["pi95_low"], fut_tot["pi95_high"], color=INDIGO, alpha=0.16, label="95% prediction interval (sum of cities)")
    ax.axvline(pd.Timestamp("2026-11-22 12:00:00"), color=SLATE, linestyle=":", linewidth=1.2)
    ax.set_ylabel("Daily Delivered Night Orders")
    ax.set_xlabel("Date (IST)")
    ax.set_title("4-Week Night Demand Forecast: Nov 23 – Dec 20, 2026 (Ridge: Log-Trend + DOW)")
    ax.legend(frameon=False, fontsize=8.5, loc="upper right")
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(FIG_DIR / "05_demand_forecast.png", dpi=200)
    plt.close(fig)

    # 6. Bonus Halo: Weekly day orders/user gap (FD vs Control) across all 16 weeks!
    hd = pd.DataFrame(halo["weekly_day_rct"])
    fig, ax = plt.subplots(figsize=(8.6, 3.4))
    colors_h = [SLATE if p == 0 else (TEAL if d > 0 else CORAL) for p, d in zip(hd["is_post"], hd["diff"])]
    ax.bar(hd["week"], hd["diff"], color=colors_h, alpha=0.88, width=0.65)
    ax.errorbar(hd["week"], hd["diff"], yerr=[hd["diff"] - hd["ci_low"], hd["ci_high"] - hd["diff"]],
                fmt="none", ecolor=NAVY, elinewidth=0.9, capsize=2.5)
    ax.axhline(0, color=NAVY, linewidth=0.9)
    ax.axvline(8.5, color=INDIGO, linestyle="--", linewidth=1.3, label="Night Owl Launch (W9)")
    ax.set_xticks(range(1, 17))
    ax.set_xlabel("Week (W1-W8 Pre-Launch A/A | W9-W16 Post-Launch)")
    ax.set_ylabel("Day Orders/User: FD − Control")
    ax.set_title(f"Daytime Halo Effect (RCT): Post-Launch Diff = {halo['rct_post_day_orders']['diff']:+.4f} ord/user (p={halo['rct_post_day_orders']['p_value']:.4f})")
    ax.legend(frameon=False, fontsize=8.5)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "06_day_halo_rct.png", dpi=200)
    plt.close(fig)

    # 7. Data Quality Funnel & Refund Trap
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.2, 3.5))
    stages = ["Raw rows", "After order_id\ndedup", "After test\nremoval", "Unique\nDELIVERED"]
    vals = [dq["raw_total_rows"], dq["after_dedup_rows"], dq["after_test_removal_rows"], dq["clean_delivered_rows"]]
    bars = ax1.bar(stages, vals, color=[SLATE, AMBER, INDIGO, TEAL], width=0.58)
    for b, v in zip(bars, vals):
        ax1.text(b.get_x() + b.get_width()/2, v + 3000, f"{v:,}", ha="center", fontsize=8.5, fontweight="bold", color=NAVY)
    ax1.set_ylim(0, 385000)
    ax1.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"{x/1000:.0f}k"))
    ax1.set_title("Cleaning Funnel (Row Counts)")

    # Refund rate trap comparison
    labels = ["Night (00-04)", "Day (06-24)"]
    linked = [ue["refund_trap"]["night_linked_pct"], ue["refund_trap"]["day_linked_pct"]]
    naive = [ue["refund_trap"]["night_naive_pct"], ue["refund_trap"]["day_naive_pct"]]
    xr = np.arange(2)
    b_l = ax2.bar(xr - 0.18, linked, 0.34, color=TEAL, label="Linked by order_id (correct)")
    b_n = ax2.bar(xr + 0.18, naive, 0.34, color=CORAL, label="By refund timestamp (naive, +6h lag)")
    for bs in (b_l, b_n):
        for b in bs:
            h = b.get_height()
            ax2.text(b.get_x() + b.get_width()/2, h + 0.08, f"{h:.2f}%", ha="center", fontsize=8.5, fontweight="bold", color=NAVY)
    ax2.set_xticks(xr)
    ax2.set_xticklabels(labels)
    ax2.set_ylim(0, 4.4)
    ax2.set_ylabel("Refund Rate (% of GMV)")
    ax2.set_title("Why Linking Refunds by order_id Matters")
    ax2.legend(frameon=False, fontsize=8, loc="upper right")
    fig.tight_layout()
    fig.savefig(FIG_DIR / "07_dq_funnel_and_refund_trap.png", dpi=200)
    plt.close(fig)


def main():
    dq = json.loads((DATA_DIR / "dq_summary.json").read_text())
    deliv = pd.read_parquet(DATA_DIR / "orders_delivered.parquet")
    sn = pd.read_parquet(DATA_DIR / "store_nights.parquet")
    ce = pd.read_parquet(DATA_DIR / "customers_exp.parquet")

    conn = sqlite3.connect(DATA_DIR / "zippto.db")
    sql_outputs, blocks = run_sql_questions(conn)
    conn.close()

    ans_df = build_answers_table(sql_outputs, blocks)
    ans_df.to_csv(DATA_DIR / "answers_12.csv", index=False)

    ue = analyze_unit_economics(deliv, sn, dq)
    exp_res = analyze_experiment(deliv, ce, sn, dq)
    halo = analyze_bonus_halo(deliv, ce)
    fcst, fcst_df = analyze_bonus_forecast(deliv, sn, dq)
    fcst_df.to_csv(DATA_DIR / "forecast_4w.csv", index=False)

    # Cross-check ALL SQL outputs vs Python within strict float tolerance!
    q01_sql = int(sql_outputs["Q01"]["rows"][0]["delivered_orders_all_16_weeks"])
    q02_sql = {r["city"]: float(r["net_gmv_inr"]) for r in sql_outputs["Q02"]["rows"]}
    q03_sql = float(sql_outputs["Q03"]["rows"][0]["night_order_share_pct"])
    q04_sql = {r["daypart"]: float(r["aov_gmv_inr"]) for r in sql_outputs["Q04"]["rows"]}
    q05_sql = {r["daypart"]: float(r["on_time_pct"]) for r in sql_outputs["Q05"]["rows"]}
    q06_sql = {r["daypart"]: float(r["contribution_margin_per_order_inr"]) for r in sql_outputs["Q06"]["rows"]}
    q07_sql = {r["city"]: float(r["cm_per_night_order_inr"]) for r in sql_outputs["Q07"]["rows"]}
    q08_sql = float(sql_outputs["Q08"]["rows"][0]["night_repeat_rate_pct"])
    q09_sql = {r["daypart"]: float(r["refund_rate_pct"]) for r in sql_outputs["Q09"]["rows"]}
    q10_sql = int(sql_outputs["Q10"]["rows"][0]["duplicate_order_rows_removed"])
    q11_sql = int(sql_outputs["Q11"]["rows"][0]["raw_utc_rows"])
    q12_sql = {r["experiment_group"]: r for r in sql_outputs["Q12"]["rows"]}

    post_p = deliv[deliv["is_post_launch"] == 1]
    pn_p = post_p[post_p["is_night"] == 1]
    pd_p = post_p[post_p["is_night"] == 0]
    cn_py = {r["city"]: r["cm_per_order"] for r in ue["by_city_night"]}
    nc_cnt = pn_p.groupby("customer_id").size()

    recon_checks = [
        ("Q01 Delivered orders (16w)", q01_sql, len(deliv), 0.0),
        ("Q02 Net GMV Bengaluru", q02_sql["Bengaluru"], float(post_p.loc[post_p["city"] == "Bengaluru", "net_gmv"].sum()), 0.05),
        ("Q02 Net GMV Mumbai", q02_sql["Mumbai"], float(post_p.loc[post_p["city"] == "Mumbai", "net_gmv"].sum()), 0.05),
        ("Q02 Net GMV Gurugram", q02_sql["Gurugram"], float(post_p.loc[post_p["city"] == "Gurugram", "net_gmv"].sum()), 0.05),
        ("Q02 Net GMV Hyderabad", q02_sql["Hyderabad"], float(post_p.loc[post_p["city"] == "Hyderabad", "net_gmv"].sum()), 0.05),
        ("Q03 Night order share (%)", q03_sql, 100.0 * len(pn_p) / len(post_p), 0.001),
        ("Q04 Night AOV (INR)", q04_sql["Night"], float(pn_p["gmv"].mean()), 0.01),
        ("Q04 Day AOV (INR)", q04_sql["Day"], float(pd_p["gmv"].mean()), 0.01),
        ("Q05 Night on-time (%)", q05_sql["Night"], 100.0 * float(pn_p["is_on_time"].mean()), 0.01),
        ("Q05 Day on-time (%)", q05_sql["Day"], 100.0 * float(pd_p["is_on_time"].mean()), 0.01),
        ("Q06 Night CM/order (INR)", q06_sql["Night"], ue["by_daypart"]["Night"]["cm_per_order"], 0.01),
        ("Q06 Day CM/order (INR)", q06_sql["Day"], ue["by_daypart"]["Day"]["cm_per_order"], 0.01),
        ("Q07 Hyderabad Night CM/ord", q07_sql["Hyderabad"], cn_py["Hyderabad"], 0.01),
        ("Q07 Bengaluru Night CM/ord", q07_sql["Bengaluru"], cn_py["Bengaluru"], 0.01),
        ("Q07 Mumbai Night CM/ord", q07_sql["Mumbai"], cn_py["Mumbai"], 0.01),
        ("Q07 Gurugram Night CM/ord", q07_sql["Gurugram"], cn_py["Gurugram"], 0.01),
        ("Q08 Night repeat rate (%)", q08_sql, 100.0 * float((nc_cnt >= 2).mean()), 0.01),
        ("Q09 Night refund rate (%)", q09_sql["Night"], ue["by_daypart"]["Night"]["refund_rate_pct"], 0.01),
        ("Q09 Day refund rate (%)", q09_sql["Day"], ue["by_daypart"]["Day"]["refund_rate_pct"], 0.01),
        ("Q10 Duplicate rows removed", q10_sql, int(dq["duplicate_order_id_rows_removed"]), 0.0),
        ("Q11 Raw UTC rows", q11_sql, int(dq["raw_utc_rows"]), 0.0),
        ("Q12 FD orders/user", float(q12_sql["free_delivery"]["night_orders_per_assigned_user"]), exp_res["itt"]["night_orders_per_user"]["mean_fd"], 0.0001),
        ("Q12 Ctrl orders/user", float(q12_sql["control"]["night_orders_per_assigned_user"]), exp_res["itt"]["night_orders_per_user"]["mean_ctrl"], 0.0001),
        ("Q12 Lift (%)", float(q12_sql["free_delivery"]["pct_lift_fd_vs_control"]), exp_res["itt"]["night_orders_per_user"]["lift_pct"], 0.01),
    ]
    reconciliation = []
    for label, s_val, p_val, tol in recon_checks:
        diff = abs(float(s_val) - float(p_val))
        assert diff <= tol, f"Reconciliation failed for {label}: SQL={s_val} vs Python={p_val} (diff={diff} > tol={tol})"
        reconciliation.append({"metric": label, "sql": float(s_val), "python": float(p_val), "abs_diff": float(diff), "tolerance": float(tol), "status": "PASS"})

    # Validate Early Morning (04-06) absent from delivered orders & exact BAND_ORDER partition
    assert int(deliv["hour"].isin([4, 5]).sum()) == 0, "Delivered orders found in 04-06 IST!"
    assert set(deliv["hour_band"].unique()) == set(BAND_ORDER), "hour_band mismatch vs BAND_ORDER!"

    # Explicit Night Contribution-Margin Reconciliation Table (Overall + Day + All 4 Cities)
    cm_reconciliation = []
    for scope, py_obj, sql_cm_ord in [
        ("Overall Night (00-04)", ue["by_daypart"]["Night"], q06_sql["Night"]),
        ("Overall Day (06-24)", ue["by_daypart"]["Day"], q06_sql["Day"]),
    ] + [
        (f"Night — {r['city']}", r, q07_sql[r["city"]]) for r in ue["by_city_night"]
    ]:
        var_tot = float(py_obj["variable_contribution_total"])
        fix_tot = float(py_obj["fixed_night_store_cost_total"])
        fl_tot = float(py_obj["fully_loaded_cm_total"])
        ord_n = int(py_obj["orders"])
        cm_ord = float(py_obj["cm_per_order"])
        assert abs((var_tot - fix_tot) - fl_tot) < 1e-4
        assert abs((fl_tot / ord_n) - cm_ord) < 1e-4
        diff = abs(cm_ord - float(sql_cm_ord))
        assert diff <= 0.01
        cm_reconciliation.append({
            "scope": scope,
            "delivered_orders": ord_n,
            "store_nights": int(py_obj["store_nights_count"]),
            "zero_order_store_nights": int(py_obj["zero_order_store_nights"]),
            "variable_contribution_total": var_tot,
            "fixed_night_store_cost_total": fix_tot,
            "fully_loaded_cm_total": fl_tot,
            "fully_loaded_cm_per_order": cm_ord,
            "sql_cm_per_order": float(sql_cm_ord),
            "abs_diff": float(diff),
            "status": "PASS",
        })

    results = {
        "dq": dq,
        "sql_answers": sql_outputs,
        "unit_economics": ue,
        "experiment": exp_res,
        "bonus_halo": halo,
        "bonus_forecast": fcst,
        "reconciliation": reconciliation,
        "cm_reconciliation": cm_reconciliation,
    }
    (DATA_DIR / "analysis_results.json").write_text(json.dumps(results, indent=2, default=str))

    make_charts(ue, exp_res, halo, fcst, fcst_df, dq)

    print("=== 12 QUESTIONS ANSWER TABLE ===")
    for _, r in ans_df.iterrows():
        print(f"  {r['id']}: {r['answer']}")

    print("\n=== NIGHT CM RECONCILIATION (OVERALL + CITIES) ===")
    for row in cm_reconciliation:
        print(f"  {row['scope']:22s}: ord={row['delivered_orders']:>7,} | var={row['variable_contribution_total']:>13,.2f} | fix={row['fixed_night_store_cost_total']:>11,.2f} | full={row['fully_loaded_cm_total']:>13,.2f} | CM/ord={row['fully_loaded_cm_per_order']:>7.2f} | SQL={row['sql_cm_per_order']:>7.2f} [{row['status']}]")

    print("\n=== EXPERIMENT KEY RESULTS ===")
    for k in ["night_conversion", "night_orders_per_user", "night_var_cm_per_user", "day_orders_per_user", "total_var_cm_per_user"]:
        v = exp_res["itt"][k]
        if "diff_pp" in v:
            print(f"  {k:24s}: fd={v['p_fd']*100:.2f}%, ctrl={v['p_ctrl']*100:.2f}%, diff={v['diff_pp']:+.2f}pp [{v['ci_low_pp']:+.2f}, {v['ci_high_pp']:+.2f}], p={v['p_value']:.4g}")
        else:
            print(f"  {k:24s}: fd={v['mean_fd']:.4f}, ctrl={v['mean_ctrl']:.4f}, diff={v['diff']:+.4f} [{v['ci_low']:+.4f}, {v['ci_high']:+.4f}], lift={v['lift_pct']:+.2f}%, p={v['p_value']:.4g}")

    print("\n=== NOVELTY EFFECT ===")
    for k, v in exp_res["novelty"].items():
        if isinstance(v, float):
            print(f"  {k:40s}: {v:.4f}")
    d_did = exp_res["novelty"]["early_minus_late_decay_did"]
    print(f"  early-minus-late decay DiD              : diff={d_did['diff']:+.5f}, p={d_did['p_value']:.4g}")

    print("\n=== DAYTIME HALO (BONUS 1) ===")
    print(f"  Obs DiD (night users vs day-only)       : {halo['obs_did_day_orders']['diff']:+.4f} ord/user (p={halo['obs_did_day_orders']['p_value']:.4g})")
    print(f"  RCT Post-Launch Day Orders (FD vs Ctrl) : {halo['rct_post_day_orders']['diff']:+.4f} ord/user ({halo['rct_post_day_orders']['lift_pct']:+.2f}%, p={halo['rct_post_day_orders']['p_value']:.4g})")
    print(f"  RCT DiD Day Orders (Post - Pre)         : {halo['rct_did_day_orders']['diff']:+.4f} ord/user (p={halo['rct_did_day_orders']['p_value']:.4g})")

    print("\n=== 4-WEEK FORECAST (BONUS 2) ===")
    print(f"  Backtest MAPE: MA14={fcst['backtest']['moving_avg_14d']['mape_pct']:.2f}%, DOW-Naive={fcst['backtest']['dow_naive']['mape_pct']:.2f}%, Ridge={fcst['backtest']['ridge_log_trend_dow']['mape_pct']:.2f}%")
    print(f"  Total 4-wk forecast: {fcst['total_4w_orders']:,.0f} orders (95% PI: [{fcst['total_4w_pi95_low']:,.0f}, {fcst['total_4w_pi95_high']:,.0f}])")
    print(f"  Projected 4-wk CM (status quo): Rs {fcst['total_4w_projected_cm_status_quo']:,.0f}")
    print("\n=== SCENARIOS ===")
    for s in ue["scenarios"]:
        print(f"  {s['scenario']:46s}: 8w_ord={s['est_8w_orders']:>8,.0f} | 8w_CM=Rs {s['est_8w_cm']:>11,.0f} | CM/ord=Rs {s['est_cm_per_order']:>6.2f}")


if __name__ == "__main__":
    main()
