"""Zippto Night Owl — Interactive Analytics Dashboard (Streamlit).

Covers:
  - M1 Data quality audit & traps
  - M2 Unit economics (GMV -> Net Revenue -> Variable & Fully Loaded CM)
  - M3 The 12 business questions with SQL queries
  - M4 Experiment readout, randomization, novelty decay & interactive P&L simulator
  - M5 KPIs, filters (city, hour band, week, experiment group), and drill-downs
  - Bonus: Daytime halo, 4-week demand forecast, offline-ready 'Ask the Data' chat
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

from src.chat_engine import answer_question

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data" / "processed"

CITY_ORDER = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
BAND_ORDER = [
    "Night (00-04)",
    "Morning (06-12)",
    "Afternoon (12-17)",
    "Evening (17-22)",
    "Late Evening (22-24)",
]
DOW_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

st.set_page_config(
    page_title="Zippto Night Owl — Profitability & Experiment Dashboard",
    page_icon="🦉",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Polished executive CSS
st.markdown("""
<style>
    .block-container { padding-top: 1.2rem; padding-bottom: 2rem; max-width: 1400px; }
    .hero-card {
        background: linear-gradient(125deg, #0F172A 0%, #1E293B 55%, #312E81 100%);
        color: #FFFFFF;
        padding: 1.35rem 1.7rem;
        border-radius: 14px;
        margin-bottom: 1rem;
        box-shadow: 0 8px 24px rgba(15, 23, 42, 0.14);
    }
    .hero-badge {
        display: inline-block;
        background: rgba(99, 102, 241, 0.28);
        border: 1px solid rgba(165, 180, 252, 0.4);
        color: #E0E7FF;
        padding: 0.18rem 0.65rem;
        border-radius: 999px;
        font-size: 0.72rem;
        font-weight: 600;
        letter-spacing: 0.04em;
        text-transform: uppercase;
        margin-bottom: 0.45rem;
    }
    .hero-title { font-size: 1.65rem; font-weight: 800; margin: 0 0 0.25rem 0; letter-spacing: -0.02em; }
    .hero-sub { font-size: 0.92rem; color: #CBD5E1; margin: 0; }
    .kpi-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 12px;
        padding: 0.85rem 1rem;
        box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
        height: 100%;
    }
    .kpi-label { font-size: 0.74rem; font-weight: 600; color: #64748B; text-transform: uppercase; letter-spacing: 0.04em; }
    .kpi-val { font-size: 1.42rem; font-weight: 800; color: #0F172A; margin: 0.15rem 0; }
    .kpi-delta { font-size: 0.78rem; font-weight: 600; color: #475569; }
    .kpi-pos { color: #059669; }
    .kpi-neg { color: #E11D48; }
    .callout {
        background: #EEF2FF;
        border-left: 4px solid #4F46E5;
        padding: 0.8rem 1rem;
        border-radius: 0 10px 10px 0;
        margin: 0.5rem 0 1rem 0;
        font-size: 0.9rem;
        color: #1E293B;
    }
    .callout-warn {
        background: #FFF1F2;
        border-left: 4px solid #E11D48;
    }
    .callout-ok {
        background: #ECFDF5;
        border-left: 4px solid #059669;
    }
    div[data-testid="stTabs"] button { font-weight: 600; font-size: 0.9rem; }
</style>
""", unsafe_allow_html=True)


@st.cache_data(show_spinner=False)
def load_data():
    cols = [
        "order_id", "customer_id", "store_id", "city", "order_date", "hour",
        "hour_band", "week", "day_of_week", "is_night", "is_post_launch",
        "gmv", "discount", "delivery_fee", "promo_code", "promised_minutes",
        "delivered_minutes", "is_on_time", "is_refunded", "refund_gmv",
        "net_gmv", "experiment_group", "rider_cost_per_order", "packaging_cost",
        "gross_profit_goods", "net_revenue", "cm_before_store",
        "night_store_cost_alloc", "contribution_margin",
    ]
    df = pd.read_parquet(DATA_DIR / "orders_delivered.parquet", columns=cols)
    df["promo_label"] = df["promo_code"].fillna("NONE")
    sn = pd.read_parquet(DATA_DIR / "store_nights.parquet")
    ce = pd.read_parquet(DATA_DIR / "customers_exp.parquet")
    results = json.loads((DATA_DIR / "analysis_results.json").read_text())
    answers = pd.read_csv(DATA_DIR / "answers_12.csv")
    fcst_df = pd.read_csv(DATA_DIR / "forecast_4w.csv")
    return df, sn, ce, results, answers, fcst_df


def kpi_html(label: str, value: str, sub: str = "", tone: str = "") -> str:
    cls = "kpi-pos" if tone == "pos" else ("kpi-neg" if tone == "neg" else "")
    return f"""
    <div class="kpi-card">
        <div class="kpi-label">{label}</div>
        <div class="kpi-val {cls}">{value}</div>
        <div class="kpi-delta">{sub}</div>
    </div>
    """


def fmt_inr(x: float, dec: int = 2) -> str:
    sign = "-" if x < 0 else ""
    return f"{sign}₹{abs(x):,.{dec}f}"


def compute_slice_kpis(sub: pd.DataFrame) -> dict:
    n = len(sub)
    if n == 0:
        return {"orders": 0}
    gmv = float(sub["gmv"].sum())
    ref = float(sub["refund_gmv"].sum())
    cust_cnt = sub.groupby("customer_id").size()
    repeat_rate = float((cust_cnt >= 2).mean() * 100.0) if len(cust_cnt) else 0.0
    return {
        "orders": n,
        "gmv": gmv,
        "net_gmv": gmv - ref,
        "aov": gmv / n,
        "cm_per_order": float(sub["contribution_margin"].mean()),
        "var_cm_per_order": float(sub["cm_before_store"].mean()),
        "total_cm": float(sub["contribution_margin"].sum()),
        "repeat_rate": repeat_rate,
        "on_time": float(sub["is_on_time"].mean() * 100.0),
        "refund_rate": float(100.0 * ref / gmv) if gmv > 0 else 0.0,
        "customers": int(len(cust_cnt)),
    }


df_all, sn_df, ce_df, results, answers_df, fcst_df = load_data()

# Sidebar Filters (M5)
with st.sidebar:
    st.markdown("## 🎛️ Dashboard Filters")
    st.caption("Filters update KPIs, charts, drill-downs & chat slice live.")

    period_mode = st.radio(
        "Time window",
        ["Since Launch (W9–W16)", "All 16 Weeks (W1–W16)", "Custom Range"],
        index=0,
    )
    if period_mode == "Since Launch (W9–W16)":
        wk_range = (9, 16)
    elif period_mode == "All 16 Weeks (W1–W16)":
        wk_range = (1, 16)
    else:
        wk_range = st.slider("Weeks (W1 = Aug 3, W9 = Launch)", 1, 16, (9, 16))

    sel_cities = st.multiselect("City", CITY_ORDER, default=CITY_ORDER)
    sel_bands = st.multiselect("Hour Band (IST)", BAND_ORDER, default=BAND_ORDER)
    sel_groups = st.multiselect(
        "Experiment Group",
        ["free_delivery", "control"],
        default=["free_delivery", "control"],
    )

    st.divider()
    st.caption("Night Owl = 00:00–04:00 IST. Cleaned, delivered orders only; refunds linked by `order_id`.")

# Apply filters
mask = (
    (df_all["week"] >= wk_range[0])
    & (df_all["week"] <= wk_range[1])
    & (df_all["city"].isin(sel_cities))
    & (df_all["hour_band"].isin(sel_bands))
    & (df_all["experiment_group"].isin(sel_groups))
)
df_f = df_all.loc[mask]

# Hero banner
st.markdown("""
<div class="hero-card">
    <div class="hero-badge">Zippto Night Owl · Round 2 Analytics Build</div>
    <div class="hero-title">Are Late-Night Orders Making or Losing Money?</div>
    <div class="hero-sub">
        <strong>Verdict: Keep &amp; Fix.</strong> Night orders lose <strong>₹21.52/order</strong> overall (-₹6.32L in 8 wks),
        but Bengaluru (-₹1.77) &amp; Mumbai (-₹9.41) are near breakeven. Ending the free-delivery waiver (novelty lift fell from
        <strong>+36.6% → -0.03%</strong> by W16) and pausing Gurugram/Hyderabad flips Night Owl to <strong>+₹0.69L / 8 wks (+₹3.90/order)</strong>.
    </div>
</div>
""", unsafe_allow_html=True)

if len(sel_cities) == 0 or len(sel_bands) == 0 or len(sel_groups) == 0 or len(df_f) == 0:
    st.warning("No orders match the current filters. Please select at least one City, Hour Band, and Experiment Group.")
    st.stop()

# Active filter pill summary
st.caption(
    f"Showing **{len(df_f):,}** delivered orders · Weeks **W{wk_range[0]}–W{wk_range[1]}** · "
    f"Cities: **{', '.join(sel_cities)}** · Groups: **{', '.join(sel_groups)}**"
)

tabs = st.tabs([
    "📊 Overview & Economics",
    "🧪 Experiment & Simulator",
    "📋 12 Questions & SQL",
    "🧹 Data Quality (M1)",
    "📈 Forecast & Halo (Bonus)",
    "💬 Ask the Data",
])

# ==============================================================================
# TAB 1: EXECUTIVE OVERVIEW & UNIT ECONOMICS (M2 + M5)
# ==============================================================================
with tabs[0]:
    k = compute_slice_kpis(df_f)
    r1 = st.columns(7)
    r1[0].markdown(kpi_html("Delivered Orders", f"{k['orders']:,}", f"{k['customers']:,} customers"), unsafe_allow_html=True)
    r1[1].markdown(kpi_html("Net GMV", f"₹{k['net_gmv']/1e7:.2f} Cr", f"Gross: ₹{k['gmv']/1e7:.2f} Cr"), unsafe_allow_html=True)
    r1[2].markdown(kpi_html("AOV (GMV)", fmt_inr(k["aov"]), "Per delivered order"), unsafe_allow_html=True)
    cm_tone = "pos" if k["cm_per_order"] >= 0 else "neg"
    r1[3].markdown(kpi_html("CM / Order (Loaded)", fmt_inr(k["cm_per_order"]), f"Var CM: {fmt_inr(k['var_cm_per_order'])}", tone=cm_tone), unsafe_allow_html=True)
    r1[4].markdown(kpi_html("Repeat Rate", f"{k['repeat_rate']:.1f}%", "≥2 orders in slice"), unsafe_allow_html=True)
    r1[5].markdown(kpi_html("On-Time %", f"{k['on_time']:.1f}%", "≤ promised mins"), unsafe_allow_html=True)
    r1[6].markdown(kpi_html("Refund Rate", f"{k['refund_rate']:.2f}%", "Linked by order_id"), unsafe_allow_html=True)

    st.markdown("<div style='height:0.6rem'></div>", unsafe_allow_html=True)
    if len(sel_groups) == 1:
        st.info("Note: Fixed night store cost (`₹2,300/store-night`) is allocated proportionally across each store-night's total orders, so filtering to one experiment arm shows that arm's allocated share of fixed store costs alongside its exact variable CM/order.")

    c_left, c_right = st.columns([1.05, 1.0])
    with c_left:
        st.subheader("Unit Economics by Hour Band")
        hb_agg = (
            df_f.groupby("hour_band", as_index=False)
            .agg(
                orders=("order_id", "count"),
                gmv=("gmv", "mean"),
                net_rev=("net_revenue", "mean"),
                rider=("rider_cost_per_order", "mean"),
                pkg=("packaging_cost", "mean"),
                store=("night_store_cost_alloc", "mean"),
                var_cm=("cm_before_store", "mean"),
                cm=("contribution_margin", "mean"),
            )
        )
        hb_agg["order_idx"] = hb_agg["hour_band"].map({b: i for i, b in enumerate(BAND_ORDER)})
        hb_agg = hb_agg.sort_values("order_idx")
        chart_hb = (
            alt.Chart(hb_agg)
            .mark_bar(cornerRadiusTopLeft=5, cornerRadiusTopRight=5)
            .encode(
                x=alt.X("hour_band:N", sort=BAND_ORDER, title=None, axis=alt.Axis(labelAngle=-15)),
                y=alt.Y("cm:Q", title="Contribution Margin / Order (₹)"),
                color=alt.condition(alt.datum.cm >= 0, alt.value("#0D9488"), alt.value("#E11D48")),
                tooltip=[
                    alt.Tooltip("hour_band:N", title="Hour Band"),
                    alt.Tooltip("orders:Q", title="Orders", format=","),
                    alt.Tooltip("gmv:Q", title="AOV (₹)", format=",.2f"),
                    alt.Tooltip("net_rev:Q", title="Net Rev/Ord (₹)", format=",.2f"),
                    alt.Tooltip("rider:Q", title="Rider Cost (₹)", format=",.2f"),
                    alt.Tooltip("store:Q", title="Store Cost/Ord (₹)", format=",.2f"),
                    alt.Tooltip("cm:Q", title="Loaded CM/Ord (₹)", format=",.2f"),
                ],
            )
            .properties(height=300)
        )
        rule = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color="#0F172A", strokeDash=[4, 4]).encode(y="y:Q")
        st.altair_chart(chart_hb + rule, use_container_width=True)

    with c_right:
        st.subheader("Night CM / Order by City vs Breakeven")
        cn_sub = df_f[df_f["is_night"] == 1]
        if len(cn_sub) > 0:
            city_n = (
                cn_sub.groupby("city", as_index=False)
                .agg(
                    orders=("order_id", "count"),
                    var_cm=("cm_before_store", "mean"),
                    store_cost=("night_store_cost_alloc", "mean"),
                    cm=("contribution_margin", "mean"),
                    total_cm=("contribution_margin", "sum"),
                )
                .sort_values("cm")
            )
            city_n["bar_color"] = np.where(
                city_n["cm"] >= 0, "#059669", np.where(city_n["cm"] > -20, "#D97706", "#E11D48")
            )
            chart_cn = (
                alt.Chart(city_n)
                .mark_bar(cornerRadiusTopRight=5, cornerRadiusBottomRight=5)
                .encode(
                    y=alt.Y("city:N", sort=city_n["city"].tolist(), title=None),
                    x=alt.X("cm:Q", title="Night CM / Order (₹)"),
                    color=alt.Color("bar_color:N", scale=None, legend=None),
                    tooltip=[
                        alt.Tooltip("city:N", title="City"),
                        alt.Tooltip("orders:Q", title="Night Orders", format=","),
                        alt.Tooltip("var_cm:Q", title="Var CM/Ord (₹)", format=",.2f"),
                        alt.Tooltip("store_cost:Q", title="Store Cost/Ord (₹)", format=",.2f"),
                        alt.Tooltip("cm:Q", title="Loaded CM/Ord (₹)", format=",.2f"),
                        alt.Tooltip("total_cm:Q", title="Total CM (₹)", format=",.0f"),
                    ],
                )
                .properties(height=300)
            )
            vr = alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(color="#0F172A").encode(x="x:Q")
            st.altair_chart(chart_cn + vr, use_container_width=True)
        else:
            st.info("Select `Night (00-04)` in Hour Band and include Weeks 9–16 to view night city margins.")

    # Full margin build-up table (Night vs Day reference + filtered)
    st.subheader("Contribution Margin Waterfall Table (Post-Launch Reference: Night vs Day)")
    ue_nd = results["unit_economics"]["by_daypart"]
    buildup = pd.DataFrame([
        ("GMV / Order", ue_nd["Night"]["gmv_per_order"], ue_nd["Day"]["gmv_per_order"]),
        ("(-) Discounts / Order", -ue_nd["Night"]["discount_per_order"], -ue_nd["Day"]["discount_per_order"]),
        ("Gross Margin on Goods (22%)", ue_nd["Night"]["gp_goods_per_order"], ue_nd["Day"]["gp_goods_per_order"]),
        ("(+) Delivery Fee / Order", ue_nd["Night"]["delivery_fee_per_order"], ue_nd["Day"]["delivery_fee_per_order"]),
        ("= Net Revenue / Order", ue_nd["Night"]["net_rev_per_order"], ue_nd["Day"]["net_rev_per_order"]),
        ("(-) Rider Cost / Order", -ue_nd["Night"]["rider_cost_per_order"], -ue_nd["Day"]["rider_cost_per_order"]),
        ("(-) Packaging Cost / Order", -ue_nd["Night"]["packaging_cost_per_order"], -ue_nd["Day"]["packaging_cost_per_order"]),
        ("= Variable CM (before store cost)", ue_nd["Night"]["var_cm_per_order"], ue_nd["Day"]["var_cm_per_order"]),
        ("(-) Fixed Night Store Cost (₹2,300/sn)", -ue_nd["Night"]["store_cost_per_order"], 0.0),
        ("= Fully Loaded CM / Order (Q6)", ue_nd["Night"]["cm_per_order"], ue_nd["Day"]["cm_per_order"]),
        ("Sensitivity: CM after 22% refund margin", ue_nd["Night"]["cm_adj_refund_22_per_order"], ue_nd["Day"]["cm_adj_refund_22_per_order"]),
        ("Sensitivity: CM after 100% refund write-off", ue_nd["Night"]["cm_adj_refund_100_per_order"], ue_nd["Day"]["cm_adj_refund_100_per_order"]),
    ], columns=["Line Item", "Night (00–04 IST)", "Day (06–24 IST)"])
    st.dataframe(
        buildup.style.format({"Night (00–04 IST)": "₹{:,.2f}", "Day (06–24 IST)": "₹{:,.2f}"}),
        use_container_width=True,
        hide_index=True,
    )

    # Interactive Drill-down Explorer (M5)
    st.divider()
    st.subheader("Interactive Drill-Down Explorer")
    d_col1, d_col2 = st.columns([1, 2])
    with d_col1:
        drill_dim = st.selectbox(
            "Drill down by",
            ["city", "store_id", "hour", "week", "day_of_week", "promo_label", "experiment_group"],
            format_func=lambda x: {
                "city": "City", "store_id": "Store ID (28 stores)", "hour": "Hour of Day (00–23 IST)",
                "week": "Week (W1–W16)", "day_of_week": "Day of Week", "promo_label": "Promo Code",
                "experiment_group": "Experiment Group",
            }[x],
        )
    with d_col2:
        drill_metric = st.selectbox(
            "Metric to visualize",
            ["cm_per_order", "orders", "aov", "on_time_pct", "refund_rate_pct", "net_gmv"],
            format_func=lambda x: {
                "cm_per_order": "Contribution Margin / Order (₹)", "orders": "Delivered Orders",
                "aov": "AOV (₹)", "on_time_pct": "On-Time %", "refund_rate_pct": "Refund Rate %", "net_gmv": "Net GMV (₹)",
            }[x],
        )

    dd = (
        df_f.groupby(drill_dim, as_index=False)
        .agg(
            orders=("order_id", "count"),
            gmv=("gmv", "sum"),
            refund_gmv=("refund_gmv", "sum"),
            net_gmv=("net_gmv", "sum"),
            aov=("gmv", "mean"),
            var_cm=("cm_before_store", "mean"),
            cm_per_order=("contribution_margin", "mean"),
            total_cm=("contribution_margin", "sum"),
            on_time_pct=("is_on_time", lambda s: s.mean() * 100.0),
        )
    )
    dd["refund_rate_pct"] = np.where(dd["gmv"] > 0, 100.0 * dd["refund_gmv"] / dd["gmv"], 0.0)
    if drill_dim == "day_of_week":
        dd["sort_k"] = dd[drill_dim].map({d: i for i, d in enumerate(DOW_ORDER)})
        dd = dd.sort_values("sort_k").drop(columns=["sort_k"])
    elif drill_dim in ("hour", "week"):
        dd = dd.sort_values(drill_dim)
    else:
        dd = dd.sort_values(drill_metric, ascending=(drill_metric == "cm_per_order"))

    dd_chart = (
        alt.Chart(dd)
        .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
        .encode(
            x=alt.X(f"{drill_dim}:O", sort=dd[drill_dim].astype(str).tolist(), title=drill_dim),
            y=alt.Y(f"{drill_metric}:Q", title=drill_metric),
            color=alt.Color("cm_per_order:Q", scale=alt.Scale(scheme="redyellowgreen", domainMid=0), legend=alt.Legend(title="CM/Ord (₹)")),
            tooltip=[drill_dim, alt.Tooltip("orders:Q", format=","), alt.Tooltip("aov:Q", format=",.2f"),
                     alt.Tooltip("cm_per_order:Q", format=",.2f"), alt.Tooltip("on_time_pct:Q", format=".2f"),
                     alt.Tooltip("refund_rate_pct:Q", format=".2f")],
        )
        .properties(height=280)
    )
    st.altair_chart(dd_chart, use_container_width=True)
    st.dataframe(
        dd.drop(columns=["gmv", "refund_gmv"]).style.format({
            "orders": "{:,}", "net_gmv": "₹{:,.0f}", "aov": "₹{:,.2f}",
            "var_cm": "₹{:,.2f}", "cm_per_order": "₹{:,.2f}", "total_cm": "₹{:,.0f}",
            "on_time_pct": "{:.2f}%", "refund_rate_pct": "{:.2f}%",
        }),
        use_container_width=True,
        hide_index=True,
    )

# ==============================================================================
# TAB 2: EXPERIMENT READOUT & INTERACTIVE SIMULATOR (M4)
# ==============================================================================
with tabs[1]:
    exp = results["experiment"]
    rand = exp["randomization"]
    itt = exp["itt"]
    nov = exp["novelty"]

    st.markdown("""
    <div class="callout callout-warn">
        <strong>Headline Experiment Verdict: End the Free-Delivery Waiver.</strong>
        Overall 8-week night orders/user rose <strong>+14.85%</strong> (p = 1.7e-10), but the effect suffered a severe
        <strong>novelty decay</strong> — crashing from <strong>+36.6% in Week 9 to -0.03% in Week 16 (p = 0.994)</strong>.
        Meanwhile, every order surrendered ₹24.73 in pure margin, costing <strong>-₹12.48/user</strong> in night variable CM (-31.0%, p = 5.5e-48).
    </div>
    """, unsafe_allow_html=True)

    ec = st.columns(5)
    ec[0].markdown(kpi_html("SRM Check (50/50)", f"p = {rand['srm_p']:.3f}", f"FD {rand['n_fd']:,} vs Ctrl {rand['n_ctrl']:,}", tone="pos"), unsafe_allow_html=True)
    ec[1].markdown(kpi_html("Night Conversion", f"{itt['night_conversion']['diff_pp']:+.2f} pp", f"p = {itt['night_conversion']['p_value']:.3f} (NS)"), unsafe_allow_html=True)
    ec[2].markdown(kpi_html("Orders / User Lift", f"+{itt['night_orders_per_user']['lift_pct']:.2f}%", f"W9: +36.6% → W16: -0.03%", tone="neg"), unsafe_allow_html=True)
    ec[3].markdown(kpi_html("Night Var CM / User", f"{fmt_inr(itt['night_var_cm_per_user']['diff'])}", f"{itt['night_var_cm_per_user']['lift_pct']:.1f}% · p = 5.5e-48", tone="neg"), unsafe_allow_html=True)
    ec[4].markdown(kpi_html("Total (N+D) Var CM/User", f"{fmt_inr(itt['total_var_cm_per_user']['diff'])}", f"p = {itt['total_var_cm_per_user']['p_value']:.3f} (sig. loss)", tone="neg"), unsafe_allow_html=True)

    st.markdown("<div style='height:0.6rem'></div>", unsafe_allow_html=True)
    ex1, ex2 = st.columns(2)
    wdf = pd.DataFrame(exp["weekly"])
    wdf["ci_lo_pct"] = (wdf["ci_low"] / wdf["orders_per_user_ctrl"]) * 100.0
    wdf["ci_hi_pct"] = (wdf["ci_high"] / wdf["orders_per_user_ctrl"]) * 100.0

    with ex1:
        st.subheader("Weekly Night Orders / Assigned User")
        wl = wdf.melt(id_vars=["week"], value_vars=["orders_per_user_fd", "orders_per_user_ctrl"], var_name="Group", value_name="Orders/User")
        wl["Group"] = wl["Group"].map({"orders_per_user_fd": "Free Delivery (₹0)", "orders_per_user_ctrl": "Control (₹25)"})
        c_wl = (
            alt.Chart(wl)
            .mark_line(point=True, strokeWidth=2.5)
            .encode(
                x=alt.X("week:O", title="Experiment Week (W9 = Launch)"),
                y=alt.Y("Orders/User:Q", scale=alt.Scale(domain=[0.065, 0.115])),
                color=alt.Color("Group:N", scale=alt.Scale(range=["#4F46E5", "#64748B"])),
                tooltip=["week:O", "Group:N", alt.Tooltip("Orders/User:Q", format=".4f")],
            )
            .properties(height=280)
        )
        st.altair_chart(c_wl, use_container_width=True)

    with ex2:
        st.subheader(f"Novelty Decay: Lift Slope {nov['lift_slope_pp_per_week']:+.2f} pp/wk (p={nov['lift_slope_p_value']:.4f})")
        band = alt.Chart(wdf).mark_area(opacity=0.18, color="#0D9488").encode(
            x=alt.X("week:O", title="Experiment Week (W9 = Launch)"),
            y=alt.Y("ci_lo_pct:Q", title="Lift % vs Control (95% CI)"),
            y2="ci_hi_pct:Q",
        )
        line = alt.Chart(wdf).mark_line(point=True, color="#0D9488", strokeWidth=2.5).encode(
            x="week:O", y="lift_pct:Q",
            tooltip=["week:O", alt.Tooltip("lift_pct:Q", title="Lift %", format="+.2f"), alt.Tooltip("p_value:Q", format=".4g")],
        )
        zero = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color="#0F172A", strokeDash=[4, 4]).encode(y="y:Q")
        st.altair_chart(band + line + zero, use_container_width=True)

    # Full ITT + Order-level stats table
    st.subheader("Full Experiment Scorecard (ITT on 42,000 Users + Conditional/Order-Level)")
    def _row(name, scope, d):
        if "diff_pp" in d:
            return (name, scope, f"{d['p_fd']*100:.2f}%", f"{d['p_ctrl']*100:.2f}%", f"{d['diff_pp']:+.2f} pp", f"[{d['ci_low_pp']:+.2f}, {d['ci_high_pp']:+.2f}]", f"{d['p_value']:.4g}")
        return (name, scope, f"{d['mean_fd']:.4f}", f"{d['mean_ctrl']:.4f}", f"{d['diff']:+.4f} ({d['lift_pct']:+.2f}%)", f"[{d['ci_low']:+.4f}, {d['ci_high']:+.4f}]", f"{d['p_value']:.4g}")

    sc_rows = [
        _row("Night conversion rate", "ITT (42k users)", itt["night_conversion"]),
        _row("Night orders / user (Q12)", "ITT (42k users)", itt["night_orders_per_user"]),
        _row("Night repeat (≥2) share of all", "ITT (42k users)", itt["night_repeat_among_all"]),
        _row("Night GMV / user (₹)", "ITT (42k users)", itt["night_gmv_per_user"]),
        _row("Night Variable CM / user (₹)", "ITT (42k users)", itt["night_var_cm_per_user"]),
        _row("Day orders / user (halo test)", "ITT (42k users)", itt["day_orders_per_user"]),
        _row("Total (N+D) Var CM / user (₹)", "ITT (42k users)", itt["total_var_cm_per_user"]),
        _row("Frequency among night converters", "Conditional*", exp["conditional"]["frequency_among_converters"]),
        _row("Night AOV / order (₹)", "Order-level*", exp["order_level"]["aov_gmv"]),
        _row("Night Variable CM / order (₹)", "Order-level*", exp["order_level"]["var_cm_per_order"]),
        _row("Night on-time rate", "Order-level*", exp["order_level"]["on_time_rate"]),
    ]
    st.dataframe(pd.DataFrame(sc_rows, columns=["Metric", "Scope", "Free Delivery", "Control", "Diff (Lift)", "95% CI", "p-value"]), use_container_width=True, hide_index=True)
    st.caption("*Conditional / order-level metrics can be affected by selection into ordering; primary causal conclusions rest on ITT across all 42,000 assigned users.")

    with st.expander("Check Randomization & Pre-Launch A/A Balance (Weeks 1–8)"):
        pre_b = rand["pre_launch_balance"]
        b_rows = [
            ("City distribution (chi-square)", "—", "—", f"χ² = {rand['city_chi2']:.3f}", f"{rand['city_p']:.4f}"),
            ("Signup date (days since min)", f"{rand['signup_balance']['mean_fd']:.2f}", f"{rand['signup_balance']['mean_ctrl']:.2f}", f"{rand['signup_balance']['diff']:+.2f}", f"{rand['signup_balance']['p_value']:.4f}"),
            ("Pre-launch active rate", f"{pre_b['pre_active']['mean_fd']*100:.2f}%", f"{pre_b['pre_active']['mean_ctrl']*100:.2f}%", f"{pre_b['pre_active']['diff']*100:+.2f} pp", f"{pre_b['pre_active']['p_value']:.4f}"),
            ("Pre-launch orders / user", f"{pre_b['pre_orders']['mean_fd']:.4f}", f"{pre_b['pre_orders']['mean_ctrl']:.4f}", f"{pre_b['pre_orders']['diff']:+.4f}", f"{pre_b['pre_orders']['p_value']:.4f}"),
            ("Pre-launch GMV / user (₹)", f"{pre_b['pre_gmv']['mean_fd']:.2f}", f"{pre_b['pre_gmv']['mean_ctrl']:.2f}", f"{pre_b['pre_gmv']['diff']:+.2f}", f"{pre_b['pre_gmv']['p_value']:.4f}"),
        ]
        st.dataframe(pd.DataFrame(b_rows, columns=["Check", "Free Delivery", "Control", "Diff / Stat", "p-value"]), use_container_width=True, hide_index=True)

    # Interactive Decision Simulator
    st.divider()
    st.subheader("🎛️ CFO Decision Simulator (8-Week & Annualized P&L)")
    sc1, sc2, sc3, sc4 = st.columns([1.4, 1, 1, 1])
    with sc1:
        sim_cities = st.multiselect("Keep Night Owl active in:", CITY_ORDER, default=["Bengaluru", "Mumbai"], key="sim_c")
    with sc2:
        sim_charge25 = st.toggle("End free delivery (₹25 fee)", value=True)
    with sc3:
        sim_stores = st.slider("Night stores per city", 2, 4, 4)
    with sc4:
        sim_drop_promo = st.toggle("Sunset NIGHT15 promo*", value=False)

    # Compute simulation using exact empirical city RCT counterfactuals!
    city_totals = ce_df.groupby("city").size().to_dict()
    city_ctrl = ce_df[ce_df["experiment_group"] == "control"].groupby("city").size().to_dict()
    post_night_all = df_all[(df_all["is_post_launch"] == 1) & (df_all["is_night"] == 1)]
    sim_ord, sim_vcm, sim_fix = 0.0, 0.0, 0.0
    for c in sim_cities:
        sim_fix += 56 * sim_stores * 2300.0
        if sim_charge25:
            sub = post_night_all[(post_night_all["city"] == c) & (post_night_all["experiment_group"] == "control")]
            scale = city_totals[c] / city_ctrl[c]
        else:
            sub = post_night_all[post_night_all["city"] == c]
            scale = 1.0
        sim_ord += len(sub) * scale
        vcm_add = sub["cm_before_store"].sum() * scale
        if sim_drop_promo:
            vcm_add += sub["discount"].sum() * 0.78 * scale
        sim_vcm += vcm_add
    sim_cm = sim_vcm - sim_fix
    sim_cm_ord = sim_cm / sim_ord if sim_ord > 0 else 0.0
    sq_cm = results["unit_economics"]["scenarios"][0]["est_8w_cm"]

    sm = st.columns(4)
    sm[0].markdown(kpi_html("Simulated 8W Orders", f"{sim_ord:,.0f}", f"vs 29,343 status quo"), unsafe_allow_html=True)
    sm[1].markdown(kpi_html("Simulated 8W CM", fmt_inr(sim_cm, 0), f"Swing vs SQ: {fmt_inr(sim_cm - sq_cm, 0)}", tone="pos" if sim_cm >= 0 else "neg"), unsafe_allow_html=True)
    sm[2].markdown(kpi_html("Simulated CM / Order", fmt_inr(sim_cm_ord), "Target > ₹0", tone="pos" if sim_cm_ord >= 0 else "neg"), unsafe_allow_html=True)
    sm[3].markdown(kpi_html("Annualized Run-Rate", f"{sim_cm*(52/8)/1e5:+.2f} L/yr", "vs -₹41.05 L/yr status quo", tone="pos" if sim_cm >= 0 else "neg"), unsafe_allow_html=True)
    st.caption("*Sunset NIGHT15 and store-consolidation scenarios assume flat demand (upper-bound sensitivity). Charge ₹25 scenario uses unbiased RCT control-arm demand.")

# ==============================================================================
# TAB 3: THE 12 QUESTIONS & SQL (M3)
# ==============================================================================
with tabs[2]:
    st.subheader("M3: Official Answer Table — All 12 Business Questions")
    st.caption("Every answer is verified identically in both SQL (`sql/12_questions.sql` on SQLite) and pandas.")
    st.dataframe(answers_df[["id", "question", "answer"]], use_container_width=True, hide_index=True)

    st.subheader("Inspect Exact SQL Query per Question")
    for _, row in answers_df.iterrows():
        with st.expander(f"{row['id']}: {row['question']}  →  {row['answer']}"):
            st.code(row["sql_query"], language="sql")

    st.divider()
    st.subheader("Interactive SQL Sandbox (runs on current delivered orders sample)")
    st.caption("Runs in-memory via SQLite on `orders_delivered` (316,981 rows) so it works live on Streamlit Cloud with zero DB file bloat.")
    custom_sql = st.text_area(
        "Try a read-only SELECT query on table `orders_delivered`:",
        value="SELECT city, COUNT(*) AS night_orders, ROUND(AVG(gmv),2) AS aov, ROUND(AVG(contribution_margin),2) AS cm_per_order\nFROM orders_delivered\nWHERE is_post_launch = 1 AND is_night = 1\nGROUP BY city\nORDER BY cm_per_order ASC;",
        height=120,
    )
    if st.button("Run SQL", type="primary"):
        if not custom_sql.strip().lower().startswith(("select", "with")):
            st.error("Only read-only SELECT / WITH queries are allowed.")
        else:
            try:
                conn = sqlite3.connect(":memory:")
                df_all.to_sql("orders_delivered", conn, index=False, chunksize=50000)
                res_df = pd.read_sql_query(custom_sql, conn)
                conn.close()
                st.dataframe(res_df, use_container_width=True, hide_index=True)
            except Exception as e:
                st.error(f"SQL error: {e}")

# ==============================================================================
# TAB 4: DATA QUALITY AUDIT (M1)
# ==============================================================================
with tabs[3]:
    dq = results["dq"]
    rt = results["unit_economics"]["refund_trap"]

    st.subheader("M1: Data Quality Audit — Issues, Affected Rows & Fixes")
    dq_rows = [
        ("Mixed UTC & IST timestamps", f"{dq['raw_utc_rows']:,} raw UTC rows (100% legacy_pos, trailing 'Z')", "Parsed UTC → Asia/Kolkata (+5:30). Prevents 17,710 night/day flips & 201 launch-boundary shifts."),
        ("Non-canonical city spellings", f"{dq['rows_with_non_canonical_city']:,} rows (13 raw spellings)", "Mapped to 4 canonical names (Bengaluru, Mumbai, Gurugram, Hyderabad); 0 mismatches vs stores/riders/customers."),
        ("Duplicate order_id rows", f"{dq['duplicate_order_id_rows_removed']:,} duplicate rows removed", f"Deduplicated AFTER city+IST normalization. Naive exact drop_duplicates() catches only {dq['exact_raw_duplicates']:,} (misses {dq['duplicate_missed_by_naive_exact_dedup']:,}!)."),
        ("Test / QA orders", f"{dq['test_rows_raw']:,} raw ({dq['test_rows_removed_after_dedup']:,} post-dedup; ₹1 GMV)", "Removed is_test=True (100% match to customer_id='C_TEST_QA'; 17 overlap with duplicates)."),
        ("Refund rows (-R, negative GMV)", f"{dq['clean_refunded_rows']:,} unique REFUNDED rows (all +360 min lag)", f"Stripped '-R' and joined to base DELIVERED order_id. Fixes {dq['refund_cross_night_day_boundary']:,} day/night boundary crossings!"),
        ("Cancelled orders", f"{dq['clean_cancelled_rows']:,} unique CANCELLED rows", "Excluded from delivered KPIs & unit economics (no delivery executed)."),
    ]
    st.dataframe(pd.DataFrame(dq_rows, columns=["Issue Found", "Rows Affected", "Fix & Why It Matters"]), use_container_width=True, hide_index=True)

    d1, d2 = st.columns(2)
    with d1:
        st.subheader("Cleaning Funnel")
        funnel = pd.DataFrame({
            "Stage": ["1. Raw CSV", "2. After order_id Dedup", "3. After Test Removal", "4. Unique DELIVERED"],
            "Rows": [dq["raw_total_rows"], dq["after_dedup_rows"], dq["after_test_removal_rows"], dq["clean_delivered_rows"]],
        })
        cf = alt.Chart(funnel).mark_bar(cornerRadiusTopLeft=5, cornerRadiusTopRight=5, color="#4F46E5").encode(
            x=alt.X("Stage:N", sort=funnel["Stage"].tolist(), title=None, axis=alt.Axis(labelAngle=-10)),
            y=alt.Y("Rows:Q", scale=alt.Scale(domain=[0, 370000])),
            tooltip=[alt.Tooltip("Stage:N"), alt.Tooltip("Rows:Q", format=",")],
        ).properties(height=270)
        st.altair_chart(cf, use_container_width=True)

    with d2:
        st.subheader("The +6 Hour Refund Timestamp Trap")
        ref_cmp = pd.DataFrame([
            {"Daypart": "Night (00-04)", "Method": "Linked by order_id (Correct)", "Refund Rate %": rt["night_linked_pct"]},
            {"Daypart": "Night (00-04)", "Method": "Naive refund timestamp (+6h lag)", "Refund Rate %": rt["night_naive_pct"]},
            {"Daypart": "Day (06-24)", "Method": "Linked by order_id (Correct)", "Refund Rate %": rt["day_linked_pct"]},
            {"Daypart": "Day (06-24)", "Method": "Naive refund timestamp (+6h lag)", "Refund Rate %": rt["day_naive_pct"]},
        ])
        cr = alt.Chart(ref_cmp).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
            x=alt.X("Daypart:N", title=None),
            xOffset="Method:N",
            y=alt.Y("Refund Rate %:Q", scale=alt.Scale(domain=[0, 4.3])),
            color=alt.Color("Method:N", scale=alt.Scale(range=["#0D9488", "#E11D48"]), legend=alt.Legend(orient="bottom")),
            tooltip=["Daypart:N", "Method:N", alt.Tooltip("Refund Rate %:Q", format=".2f")],
        ).properties(height=270)
        st.altair_chart(cr, use_container_width=True)

    st.subheader("Raw City Spellings Consolidated (13 → 4)")
    raw_c = pd.DataFrame(list(dq["raw_city_counts"].items()), columns=["Raw City Spelling", "Raw Row Count"]).sort_values("Raw Row Count", ascending=False)
    st.dataframe(raw_c, use_container_width=True, hide_index=True)

# ==============================================================================
# TAB 5: FORECAST & HALO (BONUS)
# ==============================================================================
with tabs[4]:
    fcst = results["bonus_forecast"]
    halo = results["bonus_halo"]

    st.subheader("Bonus 1: Do Night Users Order More During the Day? (Halo / Habit Check)")
    st.markdown("""
    <div class="callout">
        <strong>Result: No statistically significant daytime halo found.</strong>
        Causal RCT test comparing day orders/user in Free Delivery vs Control:
        <strong>+0.0326 ord/user (+0.95%, p = 0.275)</strong>. Observational DiD (night users vs day-only):
        <strong>-0.0530 ord/user (p = 0.089)</strong>. Even crediting the noisy daytime point estimate,
        free delivery's <em>total</em> variable CM/user is still <strong>-₹7.47 (p = 0.020)</strong>.
    </div>
    """, unsafe_allow_html=True)

    hd = pd.DataFrame(halo["weekly_day_rct"])
    hd["Phase"] = np.where(hd["is_post"] == 1, "Post-Launch (W9–W16)", "Pre-Launch A/A (W1–W8)")
    ch = alt.Chart(hd).mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3).encode(
        x=alt.X("week:O", title="Week (W1–W8 Pre-Launch | W9–W16 Post-Launch)"),
        y=alt.Y("diff:Q", title="Day Orders/User: FD − Control"),
        color=alt.Color("Phase:N", scale=alt.Scale(range=["#0D9488", "#94A3B8"])),
        tooltip=["week:O", alt.Tooltip("diff:Q", format="+.4f"), alt.Tooltip("p_value:Q", format=".4f")],
    ).properties(height=250)
    zr = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color="#0F172A").encode(y="y:Q")
    st.altair_chart(ch + zr, use_container_width=True)

    st.divider()
    st.subheader("Bonus 2: 4-Week Night Demand Forecast (Weeks 17–20: Nov 23 – Dec 20, 2026)")
    fc = st.columns(4)
    fc[0].markdown(kpi_html("4W Forecast Orders", f"{fcst['total_4w_orders']:,.0f}", f"95% PI: {fcst['total_4w_pi95_low']:,.0f}–{fcst['total_4w_pi95_high']:,.0f}"), unsafe_allow_html=True)
    fc[1].markdown(kpi_html("Projected Daily Avg", f"{fcst['total_daily_avg_fcst']:.1f}", f"vs {fcst['total_daily_avg_hist_last14']:.1f} last 14d"), unsafe_allow_html=True)
    fc[2].markdown(kpi_html("Holdout MAPE (Ridge)", f"{fcst['backtest']['ridge_log_trend_dow']['mape_pct']:.2f}%", f"MA14: {fcst['backtest']['moving_avg_14d']['mape_pct']:.2f}% · DOW: {fcst['backtest']['dow_naive']['mape_pct']:.2f}%"), unsafe_allow_html=True)
    fc[3].markdown(kpi_html("Proj. 4W Burn (SQ)", fmt_inr(fcst["total_4w_projected_cm_status_quo"], 0), "If no changes made", tone="neg"), unsafe_allow_html=True)

    city_fc_pick = st.multiselect("Show forecast for cities:", CITY_ORDER, default=CITY_ORDER, key="fc_cities")
    f_sub = fcst_df[fcst_df["city"].isin(city_fc_pick)].groupby(["order_date", "type"], as_index=False)[["forecast_orders", "pi95_low", "pi95_high"]].sum()
    f_band = alt.Chart(f_sub[f_sub["type"] == "forecast"]).mark_area(opacity=0.18, color="#4F46E5").encode(
        x=alt.X("order_date:T", title="Date (IST)"), y=alt.Y("pi95_low:Q", title="Daily Night Orders"), y2="pi95_high:Q"
    )
    f_line = alt.Chart(f_sub).mark_line(strokeWidth=2.2).encode(
        x="order_date:T", y="forecast_orders:Q",
        color=alt.Color("type:N", scale=alt.Scale(domain=["actual", "forecast"], range=["#0F172A", "#4F46E5"])),
        strokeDash=alt.StrokeDash("type:N", scale=alt.Scale(domain=["actual", "forecast"], range=[[1, 0], [5, 3]])),
        tooltip=["order_date:T", "type:N", alt.Tooltip("forecast_orders:Q", format=",.1f")],
    )
    st.altair_chart((f_band + f_line).properties(height=300), use_container_width=True)

    st.dataframe(
        pd.DataFrame(fcst["by_city"])[[
            "city", "hist_avg_daily", "fcst_avg_daily", "fcst_4w_orders",
            "fcst_4w_pi95_low", "fcst_4w_pi95_high", "fcst_orders_per_store_night", "projected_4w_cm_inr"
        ]].rename(columns={
            "city": "City", "hist_avg_daily": "Hist Daily (W15–16)", "fcst_avg_daily": "Fcst Daily",
            "fcst_4w_orders": "4W Orders", "fcst_4w_pi95_low": "PI95 Low", "fcst_4w_pi95_high": "PI95 High",
            "fcst_orders_per_store_night": "Ord/Store-Night", "projected_4w_cm_inr": "Proj. 4W CM (₹)",
        }).style.format({
            "Hist Daily (W15–16)": "{:.1f}", "Fcst Daily": "{:.1f}", "4W Orders": "{:,.0f}",
            "PI95 Low": "{:,.0f}", "PI95 High": "{:,.0f}", "Ord/Store-Night": "{:.1f}", "Proj. 4W CM (₹)": "₹{:,.0f}",
        }),
        use_container_width=True,
        hide_index=True,
    )

# ==============================================================================
# TAB 6: ASK THE DATA CHAT (BONUS 3)
# ==============================================================================
with tabs[5]:
    st.subheader("💬 Ask the Data (Offline-Ready Natural Language Analyst)")
    st.caption("Powered by a deterministic query engine wired directly to the verified SQL answers & live filtered slice — works 100% with zero API keys!")

    suggestions = [
        "What is the CFO decision?",
        "Was there a novelty effect in the experiment?",
        "Why do night orders lose money by city?",
        "Which store is best and worst at night?",
        "Do night users order more during the day?",
        "Show the 4-week night demand forecast",
        "Explain the refund timestamp trap",
        "What data quality issues were fixed?",
    ]
    st.markdown("**Quick prompts:**")
    p_cols = st.columns(4)
    clicked_prompt = None
    for i, sp in enumerate(suggestions):
        if p_cols[i % 4].button(sp, key=f"sp_{i}", use_container_width=True):
            clicked_prompt = sp

    if "chat_history" not in st.session_state:
        st.session_state.chat_history = [
            {
                "role": "assistant",
                "answer_md": "Hi! I'm the Zippto Night Owl analyst. Ask me about **unit economics**, **city margins**, **novelty effect**, **daytime halo**, **refunds**, **data quality**, or the **4-week forecast** — or click any prompt above.",
                "sql": None,
                "table_df": None,
            }
        ]

    user_q = st.chat_input("Ask a question about Zippto Night Owl...")
    active_q = clicked_prompt or user_q
    if active_q:
        st.session_state.chat_history.append({"role": "user", "text": active_q})
        resp = answer_question(active_q, df_all, df_f, results)
        st.session_state.chat_history.append({"role": "assistant", **resp})

    for msg in st.session_state.chat_history:
        with st.chat_message(msg["role"]):
            if msg["role"] == "user":
                st.write(msg["text"])
            else:
                st.markdown(msg["answer_md"])
                if msg.get("table_df") is not None:
                    st.dataframe(msg["table_df"], use_container_width=True, hide_index=True)
                if msg.get("sql"):
                    with st.expander("View backing SQL query"):
                        st.code(msg["sql"], language="sql")
