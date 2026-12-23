"""Reusable aggregation helpers for Zippto Night Owl unit economics.

Ensures fixed night-store costs are ALWAYS summed from the full store-nights
table (including zero-order store-nights) and never silently lost via row-level
order joins.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def compute_margin_summary(
    orders_df: pd.DataFrame,
    store_nights_df: pd.DataFrame,
    include_fixed_night_store_cost: bool = True,
    gm_rate: float = 0.22,
    fixed_cost_scale: float = 1.0,
) -> dict:
    """Compute financially consistent margin build-up at an aggregation level.

    Parameters
    ----------
    orders_df:
        Cleaned DELIVERED orders slice (never includes REFUNDED/CANCELLED/test rows).
    store_nights_df:
        Applicable night-enabled store-nights rows (including zero-order store-nights!).
    include_fixed_night_store_cost:
        If True, deducts sum(store_nights_df['night_store_cost']) * fixed_cost_scale.
    gm_rate:
        Merchandise gross margin rate from cost_sheet.json (default 0.22).
    fixed_cost_scale:
        Optional factor (e.g., for attributing store-night fixed cost across a
        filtered experiment arm or hour sub-slice). Defaults to 1.0 (exact full cost).
    """
    n = int(len(orders_df))
    fixed_cost = (
        float(store_nights_df["night_store_cost"].sum()) * float(fixed_cost_scale)
        if include_fixed_night_store_cost and len(store_nights_df) > 0
        else 0.0
    )
    n_store_nights = int(len(store_nights_df)) if include_fixed_night_store_cost else 0
    zero_order_sn = (
        int((store_nights_df["night_orders"] == 0).sum())
        if include_fixed_night_store_cost and "night_orders" in store_nights_df.columns
        else 0
    )

    if n == 0:
        return {
            "orders": 0,
            "gmv_total": 0.0,
            "discount_total": 0.0,
            "refund_gmv_total": 0.0,
            "net_gmv_total": 0.0,
            "merchandise_gross_profit_total": 0.0,
            "delivery_fee_total": 0.0,
            "net_rev_total": 0.0,
            "rider_cost_total": 0.0,
            "packaging_cost_total": 0.0,
            "variable_contribution_total": 0.0,
            "fixed_night_store_cost_total": fixed_cost,
            "fully_loaded_cm_total": -fixed_cost,
            "store_nights_count": n_store_nights,
            "zero_order_store_nights": zero_order_sn,
            "gmv_per_order": None,
            "discount_per_order": None,
            "gp_goods_per_order": None,
            "delivery_fee_per_order": None,
            "net_rev_per_order": None,
            "rider_cost_per_order": None,
            "packaging_cost_per_order": None,
            "var_cm_per_order": None,
            "store_cost_per_order": None,
            "cm_per_order": None,
            "total_cm": -fixed_cost,
            "cm_adj_refund_22_per_order": None,
            "cm_adj_refund_100_per_order": None,
            "refund_rate_pct": None,
            "on_time_pct": None,
        }

    gmv = float(orders_df["gmv"].sum())
    disc = float(orders_df["discount"].sum())
    fee = float(orders_df["delivery_fee"].sum())
    ref = float(orders_df["refund_gmv"].sum()) if "refund_gmv" in orders_df.columns else 0.0
    gp_goods = gm_rate * (gmv - disc)
    # cost_sheet.json defines net_revenue = 22%*(GMV-discount) + delivery_fee
    # We expose both the individual components and the total variable margin base.
    net_rev = gp_goods + fee
    rider = float(orders_df["rider_cost_per_order"].sum())
    pkg = float(orders_df["packaging_cost"].sum())
    var_cm = net_rev - rider - pkg
    fully_loaded_cm = var_cm - fixed_cost
    cm_ref22 = fully_loaded_cm - gm_rate * ref
    cm_ref100 = fully_loaded_cm - ref

    return {
        "orders": n,
        "gmv_total": gmv,
        "discount_total": disc,
        "refund_gmv_total": ref,
        "net_gmv_total": gmv - ref,
        "merchandise_gross_profit_total": gp_goods,
        "delivery_fee_total": fee,
        "net_rev_total": net_rev,
        "rider_cost_total": rider,
        "packaging_cost_total": pkg,
        "variable_contribution_total": var_cm,
        "fixed_night_store_cost_total": fixed_cost,
        "fully_loaded_cm_total": fully_loaded_cm,
        "store_nights_count": n_store_nights,
        "zero_order_store_nights": zero_order_sn,
        # Per-order metrics (divide total by delivered orders — zero-order store-nights preserved!)
        "gmv_per_order": gmv / n,
        "discount_per_order": disc / n,
        "gp_goods_per_order": gp_goods / n,
        "delivery_fee_per_order": fee / n,
        "net_rev_per_order": net_rev / n,
        "rider_cost_per_order": rider / n,
        "packaging_cost_per_order": pkg / n,
        "var_cm_per_order": var_cm / n,
        "store_cost_per_order": fixed_cost / n,
        "cm_per_order": fully_loaded_cm / n,
        "total_cm": fully_loaded_cm,
        "cm_adj_refund_22_per_order": cm_ref22 / n,
        "cm_adj_refund_100_per_order": cm_ref100 / n,
        "refund_rate_pct": (100.0 * ref / gmv) if gmv > 0 else 0.0,
        "on_time_pct": float(100.0 * orders_df["is_on_time"].mean()),
    }


def compute_fixed_cost_for_slice(
    df_all: pd.DataFrame,
    df_filtered: pd.DataFrame,
    sn_df: pd.DataFrame,
    cities: list[str],
    date_start: str,
    date_end: str,
    include_night_band: bool,
    selected_bands: list[str],
    selected_groups: list[str],
) -> tuple[float, int, str]:
    """Compute fixed night-store cost for a dashboard filter slice directly from store_nights.

    Returns (fixed_cost_inr, applicable_store_nights_count, explanation_note).
    - Full Night (00-04) & both experiment groups: EXACT sum of store_nights (incl. zero-order).
    - Partial experiment group or single hour inside night: scales applicable store-nights
      by the filtered slice's share of total delivered night orders in those same
      (city, date) store-nights — AND explains this clearly in the UI note.
    """
    if not include_night_band or len(cities) == 0:
        return 0.0, 0, "No night-window orders selected — fixed night store cost is ₹0."

    sn_sub = sn_df[
        (sn_df["city"].isin(cities))
        & (sn_df["order_date"] >= date_start)
        & (sn_df["order_date"] <= date_end)
    ]
    full_fixed = float(sn_sub["night_store_cost"].sum())
    n_sn = int(len(sn_sub))
    if n_sn == 0:
        return 0.0, 0, "Selected period is before Night Owl launch (Sep 28, 2026) — fixed night store cost is ₹0."

    full_groups = len(set(selected_groups)) == 2
    if full_groups:
        # Check if user filtered out specific hours? (Hour band filter keeps whole 00-04 night band!)
        zero_sn = int((sn_sub["night_orders"] == 0).sum()) if "night_orders" in sn_sub.columns else 0
        note = (
            f"Exact fixed night store cost from store_nights ({n_sn:,} store-nights × ₹2,300"
            + (f", incl. {zero_sn} zero-order store-nights" if zero_sn else ", 0 zero-order store-nights")
            + f" = ₹{full_fixed:,.0f})."
        )
        return full_fixed, n_sn, note

    # Partial experiment group: attribute fixed cost proportionally to that group's share of night orders
    # in the matching (city, date) window — never dropping store-nights!
    base_night = df_all[
        (df_all["is_post_launch"] == 1)
        & (df_all["is_night"] == 1)
        & (df_all["city"].isin(cities))
        & (df_all["order_date"] >= date_start)
        & (df_all["order_date"] <= date_end)
    ]
    filt_night = df_filtered[df_filtered["is_night"] == 1]
    share = (len(filt_night) / len(base_night)) if len(base_night) > 0 else 0.0
    alloc_fixed = full_fixed * share
    note = (
        f"Filtered to {', '.join(selected_groups)}: attributing {share*100:.1f}% of the "
        f"{n_sn:,} applicable store-nights' fixed cost (₹{alloc_fixed:,.0f} of ₹{full_fixed:,.0f}). "
        f"Select both experiment groups for unallocated exact store-night totals."
    )
    return alloc_fixed, n_sn, note
