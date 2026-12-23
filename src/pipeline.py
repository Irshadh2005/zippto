"""Reproducible ETL and data quality pipeline for Zippto Night Owl (v1.1).

Produces:
  - data/processed/orders_delivered.parquet   (clean delivered orders, linked refunds & costs)
  - data/processed/orders_clean_all.parquet   (all clean non-test unique rows: DELIVERED/CANCELLED/REFUNDED)
  - data/processed/store_nights.parquet       (all 896 night-enabled store-nights since launch)
  - data/processed/customers_exp.parquet      (customers + experiment assignment)
  - data/processed/dq_summary.json            (before/after audit metrics for M1)
  - data/processed/zippto.db                  (SQLite DB for running & verifying SQL queries)
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw" / "extracted"
OUT_DIR = ROOT / "data" / "processed"
OUT_DIR.mkdir(parents=True, exist_ok=True)

START_DATE = pd.Timestamp("2026-08-03 00:00:00")
LAUNCH_DATE = pd.Timestamp("2026-09-28 00:00:00")
END_DATE = pd.Timestamp("2026-11-22 00:00:00")  # inclusive last order date

CITY_MAP = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}


def assign_hour_band(hour: int) -> str:
    if 0 <= hour < 4:
        return "Night (00-04)"
    if 6 <= hour < 12:
        return "Morning (06-12)"
    if 12 <= hour < 17:
        return "Afternoon (12-17)"
    if 17 <= hour < 22:
        return "Evening (17-22)"
    if 22 <= hour <= 23:
        return "Late Evening (22-24)"
    return "Early Morning (04-06)"


def run_pipeline() -> dict:
    # 1. Load raw files
    orders_raw = pd.read_csv(RAW_DIR / "orders.csv", low_memory=False)
    raw_null_counts = {k: int(v) for k, v in orders_raw.isna().sum().to_dict().items()}
    customers = pd.read_csv(RAW_DIR / "customers.csv", low_memory=False)
    stores = pd.read_csv(RAW_DIR / "stores.csv")
    riders = pd.read_csv(RAW_DIR / "riders.csv")
    exp = pd.read_csv(RAW_DIR / "experiment_assignment.csv", low_memory=False)
    rider_cost = pd.read_csv(RAW_DIR / "cost_rider_by_hour.csv")
    cost_sheet = json.loads((RAW_DIR / "cost_sheet.json").read_text())

    n_raw = len(orders_raw)
    raw_city_counts = orders_raw["city"].value_counts().to_dict()
    raw_status_counts = orders_raw["status"].value_counts().to_dict()
    raw_source_counts = orders_raw["source_system"].value_counts().to_dict()

    # Exact raw duplicates (naive drop_duplicates before normalization)
    n_exact_raw_dups = int(orders_raw.duplicated().sum())

    # 2. Standardize city spellings
    df = orders_raw.copy()
    df["city_raw"] = df["city"]
    df["city"] = df["city"].str.strip().str.lower().map(CITY_MAP)
    assert df["city"].isna().sum() == 0, "Unmapped city found!"
    n_city_renamed = int((df["city_raw"] != df["city"]).sum())

    # 3. Parse timestamps to IST (legacy_pos = UTC with 'Z', app = IST naive)
    is_utc = df["source_system"] == "legacy_pos"
    n_raw_utc = int(is_utc.sum())
    n_raw_z = int(df["created_at"].str.endswith("Z").sum())
    assert n_raw_utc == n_raw_z, "Mismatch between source_system=='legacy_pos' and trailing 'Z'!"

    ts_ist = pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns]")
    ts_utc_parsed = pd.to_datetime(df.loc[is_utc, "created_at"], utc=True)
    ts_ist.loc[is_utc] = ts_utc_parsed.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    ts_ist.loc[~is_utc] = pd.to_datetime(df.loc[~is_utc, "created_at"])
    assert ts_ist.isna().sum() == 0, "Timestamp parse failure!"
    df["created_at_raw"] = df["created_at"]
    df["created_at_ist"] = ts_ist
    df["was_utc"] = is_utc

    # Measure UTC -> IST boundary flip impact on raw rows
    raw_naive_utc = pd.to_datetime(
        df.loc[is_utc, "created_at_raw"].str.replace("Z", "", regex=False).str.replace("T", " ", regex=False)
    )
    utc_flip_night_to_day = int(((raw_naive_utc.dt.hour < 4) & (df.loc[is_utc, "created_at_ist"].dt.hour >= 4)).sum())
    utc_flip_day_to_night = int(((raw_naive_utc.dt.hour >= 4) & (df.loc[is_utc, "created_at_ist"].dt.hour < 4)).sum())
    utc_flip_launch = int(((raw_naive_utc < LAUNCH_DATE) & (df.loc[is_utc, "created_at_ist"] >= LAUNCH_DATE)).sum())

    # 4. Deduplicate by order_id AFTER city & timestamp normalization
    #    Prefer 'app' over 'legacy_pos' when both exist (all core fields verified identical).
    dup_grp = df[df.duplicated(subset=["order_id"], keep=False)].groupby("order_id")
    n_dup_cross_system = int((dup_grp["source_system"].nunique() > 1).sum())
    n_dup_cross_city = int((dup_grp["city_raw"].nunique() > 1).sum())

    # Verify zero core-field discrepancies across duplicates after normalization
    core_cols = [
        "order_id", "customer_id", "store_id", "rider_id", "city",
        "created_at_ist", "status", "gmv", "discount", "delivery_fee",
        "promo_code", "promised_minutes", "delivered_minutes", "is_test",
    ]
    n_dup_exact_after_norm = int(df.duplicated(subset=core_cols).sum())
    n_dup_order_id = int(df.duplicated(subset=["order_id"]).sum())
    assert n_dup_exact_after_norm == n_dup_order_id, "Non-identical duplicate order_ids remain after normalization!"

    df_sorted = df.sort_values(["order_id", "source_system"], kind="mergesort")
    dup_mask = df_sorted.duplicated(subset=["order_id"], keep="first")
    dup_rows_by_status = df_sorted.loc[dup_mask, "status"].value_counts().to_dict()
    dup_rows_test_overlap = int((dup_mask & df_sorted["is_test"]).sum())
    df_dedup = df_sorted.loc[~dup_mask].copy()
    n_after_dedup = len(df_dedup)

    # 5. Remove test / QA orders (is_test == True <=> customer_id == 'C_TEST_QA')
    n_test_raw = int(df["is_test"].sum())
    n_test_after_dedup = int(df_dedup["is_test"].sum())
    test_by_status_after_dedup = df_dedup.loc[df_dedup["is_test"], "status"].value_counts().to_dict()
    assert int((df["is_test"] != (df["customer_id"] == "C_TEST_QA")).sum()) == 0
    df_clean = df_dedup.loc[~df_dedup["is_test"]].copy()
    n_after_test = len(df_clean)

    # 6. Cross-table referential & city consistency checks
    assert int((~df_clean["store_id"].isin(stores["store_id"])).sum()) == 0
    assert int((~df_clean["rider_id"].isin(riders["rider_id"])).sum()) == 0
    assert int((~df_clean["customer_id"].isin(customers["customer_id"])).sum()) == 0
    assert int((~df_clean["customer_id"].isin(exp["customer_id"])).sum()) == 0

    chk = (
        df_clean[["order_id", "city", "store_id", "rider_id", "customer_id"]]
        .merge(stores[["store_id", "city"]].rename(columns={"city": "store_city"}), on="store_id")
        .merge(riders[["rider_id", "city"]].rename(columns={"city": "rider_city"}), on="rider_id")
        .merge(customers[["customer_id", "city"]].rename(columns={"city": "cust_city"}), on="customer_id")
    )
    assert (chk["city"] == chk["store_city"]).all()
    assert (chk["city"] == chk["rider_city"]).all()
    assert (chk["city"] == chk["cust_city"]).all()

    # 7. Separate DELIVERED, CANCELLED, REFUNDED and link refunds to base order_id
    df_clean["order_date"] = df_clean["created_at_ist"].dt.strftime("%Y-%m-%d")
    df_clean["hour"] = df_clean["created_at_ist"].dt.hour
    df_clean["is_night"] = (df_clean["hour"] < 4).astype(int)
    df_clean["is_post_launch"] = (df_clean["created_at_ist"] >= LAUNCH_DATE).astype(int)
    df_clean["week"] = ((df_clean["created_at_ist"] - START_DATE).dt.days // 7) + 1
    df_clean["hour_band"] = df_clean["hour"].map(assign_hour_band)
    df_clean["day_of_week"] = df_clean["created_at_ist"].dt.day_name()
    df_clean["dow_num"] = df_clean["created_at_ist"].dt.dayofweek

    cancelled = df_clean[df_clean["status"] == "CANCELLED"].copy()
    refunds = df_clean[df_clean["status"] == "REFUNDED"].copy()
    delivered = df_clean[df_clean["status"] == "DELIVERED"].copy()

    # Validate hour_band partition completeness & Early Morning (04-06 IST) check
    assert int(delivered["hour_band"].isna().sum()) == 0, "Null hour_band found on delivered orders!"
    assert int(delivered["hour_band"].value_counts().sum()) == len(delivered), "hour_band partition mismatch!"
    early_morning_delivered = int(delivered["hour"].isin([4, 5]).sum())
    early_morning_refunds = int(df_clean.loc[df_clean["hour"].isin([4, 5]) & (df_clean["status"] == "REFUNDED")].shape[0])
    assert early_morning_delivered == 0, f"Unexpected delivered orders in 04-06 IST: {early_morning_delivered}"
    delivered_hour_band_counts = {k: int(v) for k, v in delivered["hour_band"].value_counts().to_dict().items()}

    refunds["base_order_id"] = refunds["order_id"].str.replace(r"-R$", "", regex=True)
    assert refunds["base_order_id"].isin(delivered["order_id"]).all(), "Orphan refund!"
    assert int(refunds["base_order_id"].duplicated().sum()) == 0, "Duplicate refund for same order!"
    assert (refunds["gmv"] < 0).all(), "Non-negative refund GMV!"

    # Measure refund lag & boundary crossings
    ref_chk = refunds[["base_order_id", "created_at_ist", "gmv"]].merge(
        delivered[["order_id", "created_at_ist", "is_night", "is_post_launch", "gmv"]].rename(
            columns={
                "order_id": "base_order_id",
                "created_at_ist": "base_ts",
                "is_night": "base_is_night",
                "is_post_launch": "base_is_post",
                "gmv": "base_gmv",
            }
        ),
        on="base_order_id",
    )
    ref_lag_min = (ref_chk["created_at_ist"] - ref_chk["base_ts"]).dt.total_seconds() / 60.0
    ref_is_night = (ref_chk["created_at_ist"].dt.hour < 4).astype(int)
    ref_is_post = (ref_chk["created_at_ist"] >= LAUNCH_DATE).astype(int)
    refund_cross_band = int((ref_is_night != ref_chk["base_is_night"]).sum())
    refund_day_to_night = int(((ref_chk["base_is_night"] == 0) & (ref_is_night == 1)).sum())
    refund_night_to_day = int(((ref_chk["base_is_night"] == 1) & (ref_is_night == 0)).sum())
    refund_cross_launch = int((ref_is_post != ref_chk["base_is_post"]).sum())

    # Aggregate refunds onto delivered orders
    ref_agg = refunds[["base_order_id", "gmv", "created_at_ist"]].rename(
        columns={"base_order_id": "order_id", "gmv": "refund_gmv_neg", "created_at_ist": "refunded_at_ist"}
    )
    delivered = delivered.merge(ref_agg, on="order_id", how="left")
    delivered["is_refunded"] = delivered["refund_gmv_neg"].notna().astype(int)
    delivered["refund_gmv"] = (-delivered["refund_gmv_neg"].fillna(0.0)).round(2)
    delivered["net_gmv"] = (delivered["gmv"] - delivered["refund_gmv"]).round(2)
    delivered["is_on_time"] = (delivered["delivered_minutes"] <= delivered["promised_minutes"]).astype(int)

    # Join dimensions & costs
    delivered = delivered.merge(stores[["store_id", "night_enabled"]], on="store_id", how="left")
    delivered = delivered.merge(exp[["customer_id", "experiment_group", "assigned_at"]], on="customer_id", how="left")
    delivered = delivered.merge(rider_cost, on="hour", how="left")

    gm_rate = float(cost_sheet["gross_margin_on_goods"])
    pkg_cost = float(cost_sheet["packaging_cost_per_order"])
    store_night_cost = float(cost_sheet["night_store_cost_per_store_per_night_inr"])

    delivered["packaging_cost"] = pkg_cost
    delivered["gross_profit_goods"] = gm_rate * (delivered["gmv"] - delivered["discount"])
    delivered["net_revenue"] = delivered["gross_profit_goods"] + delivered["delivery_fee"]
    delivered["variable_cost"] = delivered["rider_cost_per_order"] + delivered["packaging_cost"]
    delivered["cm_before_store"] = delivered["net_revenue"] - delivered["variable_cost"]

    # Build complete store-nights grid (all night-enabled stores x every night since launch)
    night_stores = stores.loc[stores["night_enabled"], ["store_id", "city"]].copy()
    night_dates = pd.date_range(LAUNCH_DATE, END_DATE, freq="D").strftime("%Y-%m-%d").tolist()
    sn_grid = pd.MultiIndex.from_product(
        [night_stores["store_id"].tolist(), night_dates], names=["store_id", "order_date"]
    ).to_frame(index=False)
    sn_grid = sn_grid.merge(night_stores, on="store_id", how="left")
    sn_grid["night_store_cost"] = store_night_cost
    sn_grid["week"] = ((pd.to_datetime(sn_grid["order_date"]) - START_DATE).dt.days // 7) + 1

    post_night_counts = (
        delivered.loc[(delivered["is_post_launch"] == 1) & (delivered["is_night"] == 1)]
        .groupby(["store_id", "order_date"], as_index=False)
        .size()
        .rename(columns={"size": "night_orders"})
    )
    sn_grid = sn_grid.merge(post_night_counts, on=["store_id", "order_date"], how="left")
    sn_grid["night_orders"] = sn_grid["night_orders"].fillna(0).astype(int)
    sn_grid["allocated_cost_per_order"] = np.where(
        sn_grid["night_orders"] > 0, sn_grid["night_store_cost"] / sn_grid["night_orders"], np.nan
    )

    # Allocate store-night fixed cost onto delivered night orders ONLY as an
    # informational order-level attribution column. Official KPIs, SQL Q6/Q7, and
    # aggregate charts MUST sum store_nights.night_store_cost directly so
    # zero-order store-nights are NEVER silently dropped!
    delivered = delivered.merge(
        sn_grid[["store_id", "order_date", "allocated_cost_per_order"]].rename(
            columns={"allocated_cost_per_order": "night_store_cost_alloc"}
        ),
        on=["store_id", "order_date"],
        how="left",
    )
    delivered["night_store_cost_alloc"] = np.where(
        (delivered["is_post_launch"] == 1) & (delivered["is_night"] == 1),
        delivered["night_store_cost_alloc"].fillna(0.0),
        0.0,
    )
    delivered["merchandise_gross_profit"] = delivered["gross_profit_goods"]
    delivered["variable_contribution"] = delivered["cm_before_store"]
    delivered["contribution_margin"] = delivered["cm_before_store"] - delivered["night_store_cost_alloc"]

    # Validate zero-order safety: when zero_order_sn == 0, row-level sum matches store_nights exactly.
    zero_sn_count = int((sn_grid["night_orders"] == 0).sum())
    if zero_sn_count == 0:
        assert abs(delivered["night_store_cost_alloc"].sum() - sn_grid["night_store_cost"].sum()) < 1e-4

    # Also compute refund-adjusted contribution margin sensitivities for unit economics analysis
    #   Sensitivity A: deduct 22% of refunded GMV (goods margin lost on refunded items)
    #   Sensitivity B: deduct 100% of refunded GMV (full write-off, worst case)
    delivered["cm_adj_refund_22"] = delivered["contribution_margin"] - gm_rate * delivered["refund_gmv"]
    delivered["cm_adj_refund_100"] = delivered["contribution_margin"] - delivered["refund_gmv"]

    # Format strings for parquet / sqlite cleanly
    delivered["created_at_ist_str"] = delivered["created_at_ist"].dt.strftime("%Y-%m-%d %H:%M:%S")
    delivered["refunded_at_ist_str"] = delivered["refunded_at_ist"].dt.strftime("%Y-%m-%d %H:%M:%S")
    df_clean["created_at_ist_str"] = df_clean["created_at_ist"].dt.strftime("%Y-%m-%d %H:%M:%S")

    customers_exp = customers.merge(exp, on="customer_id", how="left")

    # 8. Save parquet outputs
    keep_cols = [
        "order_id", "customer_id", "store_id", "rider_id", "city",
        "created_at_ist", "created_at_ist_str", "order_date", "hour", "hour_band",
        "week", "day_of_week", "dow_num", "is_night", "is_post_launch",
        "source_system", "was_utc", "status", "gmv", "discount", "delivery_fee",
        "promo_code", "promised_minutes", "delivered_minutes", "is_on_time",
        "is_refunded", "refund_gmv", "net_gmv", "refunded_at_ist_str",
        "night_enabled", "experiment_group", "assigned_at",
        "rider_cost_per_order", "packaging_cost", "gross_profit_goods",
        "merchandise_gross_profit", "net_revenue", "variable_cost",
        "cm_before_store", "variable_contribution",
        "night_store_cost_alloc", "contribution_margin",
        "cm_adj_refund_22", "cm_adj_refund_100",
    ]
    delivered[keep_cols].to_parquet(OUT_DIR / "orders_delivered.parquet", index=False)
    df_clean.to_parquet(OUT_DIR / "orders_clean_all.parquet", index=False)
    sn_grid.to_parquet(OUT_DIR / "store_nights.parquet", index=False)
    customers_exp.to_parquet(OUT_DIR / "customers_exp.parquet", index=False)

    # 9. Build SQLite DB for verifiable SQL queries
    db_path = OUT_DIR / "zippto.db"
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(db_path)

    # Raw table (subset needed for raw Q10/Q11 SQL checks + full columns)
    orders_raw.to_sql("orders_raw", conn, index=False, chunksize=50000)

    # Normalized clean orders (all statuses: DELIVERED, CANCELLED, REFUNDED)
    clean_sql_cols = [
        "order_id", "customer_id", "store_id", "rider_id", "city",
        "created_at_ist_str", "order_date", "hour", "is_night", "is_post_launch",
        "week", "source_system", "was_utc", "status", "gmv", "discount",
        "delivery_fee", "promo_code", "promised_minutes", "delivered_minutes",
    ]
    clean_sql = df_clean[clean_sql_cols].rename(columns={"created_at_ist_str": "created_at_ist"})
    clean_sql["was_utc"] = clean_sql["was_utc"].astype(int)
    # Materialize base_order_id so refund joins use an index (makes SQLite < 2s instead of ~14 min!)
    clean_sql["base_order_id"] = np.where(
        clean_sql["status"] == "REFUNDED",
        clean_sql["order_id"].str.replace(r"-R$", "", regex=True),
        clean_sql["order_id"],
    )
    clean_sql.to_sql("orders_clean", conn, index=False, chunksize=50000)

    # Dimensions & cost tables
    customers.to_sql("customers", conn, index=False)
    stores_sql = stores.copy()
    stores_sql["night_enabled"] = stores_sql["night_enabled"].astype(int)
    stores_sql.to_sql("stores", conn, index=False)
    riders.to_sql("riders", conn, index=False)
    exp.to_sql("experiment_assignment", conn, index=False)
    rider_cost.to_sql("cost_rider_by_hour", conn, index=False)
    sn_grid.to_sql("store_nights", conn, index=False)

    # Indexes for snappy SQL
    conn.executescript("""
        CREATE INDEX idx_oc_status ON orders_clean(status);
        CREATE INDEX idx_oc_order_id ON orders_clean(order_id);
        CREATE INDEX idx_oc_base_oid ON orders_clean(base_order_id);
        CREATE INDEX idx_oc_status_base ON orders_clean(status, base_order_id);
        CREATE INDEX idx_oc_post_night ON orders_clean(status, is_post_launch, is_night);
        CREATE INDEX idx_oc_cust ON orders_clean(customer_id);
        CREATE INDEX idx_exp_cust ON experiment_assignment(customer_id);
        CREATE INDEX idx_raw_oid ON orders_raw(order_id);
    """)
    conn.close()

    # 10. Save DQ audit JSON
    invalid_checks = {
        "delivered_gmv_le_zero": int((delivered["gmv"] <= 0).sum()),
        "delivered_discount_invalid": int(((delivered["discount"] < 0) | (delivered["discount"] > delivered["gmv"])).sum()),
        "delivered_delivery_fee_negative": int((delivered["delivery_fee"] < 0).sum()),
        "delivered_minutes_missing_or_le_zero": int((delivered["delivered_minutes"].isna() | (delivered["delivered_minutes"] <= 0)).sum()),
        "orphan_refunds": int((~refunds["base_order_id"].isin(delivered["order_id"])).sum()),
        "duplicate_refunds_per_order": int(refunds["base_order_id"].duplicated().sum()),
        "city_store_mismatches": 0,
        "city_rider_mismatches": 0,
        "city_customer_mismatches": 0,
        "unmapped_cities": 0,
        "timestamp_parse_failures": 0,
    }
    dq_summary = {
        "raw_total_rows": n_raw,
        "raw_null_counts": raw_null_counts,
        "invalid_records_checked": invalid_checks,
        "raw_status_counts": raw_status_counts,
        "raw_source_counts": raw_source_counts,
        "raw_city_counts": raw_city_counts,
        "raw_city_unique_count": len(raw_city_counts),
        "clean_city_unique_count": int(df_clean["city"].nunique()),
        "rows_with_non_canonical_city": n_city_renamed,
        "raw_utc_rows": n_raw_utc,
        "raw_utc_rows_with_z": n_raw_z,
        "utc_flip_night_to_day": utc_flip_night_to_day,
        "utc_flip_day_to_night": utc_flip_day_to_night,
        "utc_flip_total_night_day": utc_flip_night_to_day + utc_flip_day_to_night,
        "utc_flip_cross_launch": utc_flip_launch,
        "exact_raw_duplicates": n_exact_raw_dups,
        "duplicate_order_id_rows_removed": n_dup_order_id,
        "duplicate_missed_by_naive_exact_dedup": n_dup_order_id - n_exact_raw_dups,
        "duplicate_pairs_cross_system_utc_ist": n_dup_cross_system,
        "duplicate_pairs_cross_city_spelling": n_dup_cross_city,
        "duplicate_rows_by_status": dup_rows_by_status,
        "duplicate_rows_test_overlap": dup_rows_test_overlap,
        "duplicate_non_test_rows": n_dup_order_id - dup_rows_test_overlap,
        "after_dedup_rows": n_after_dedup,
        "test_rows_raw": n_test_raw,
        "test_rows_removed_after_dedup": n_test_after_dedup,
        "test_rows_by_status_after_dedup": test_by_status_after_dedup,
        "after_test_removal_rows": n_after_test,
        "clean_delivered_rows": len(delivered),
        "clean_cancelled_rows": len(cancelled),
        "clean_refunded_rows": len(refunds),
        "refund_lag_minutes_min": float(ref_lag_min.min()),
        "refund_lag_minutes_max": float(ref_lag_min.max()),
        "refund_cross_night_day_boundary": refund_cross_band,
        "refund_day_to_night": refund_day_to_night,
        "refund_night_to_day": refund_night_to_day,
        "refund_cross_launch_boundary": refund_cross_launch,
        "store_nights_expected": len(sn_grid),
        "store_nights_with_orders": int((sn_grid["night_orders"] > 0).sum()),
        "store_nights_zero_orders": int((sn_grid["night_orders"] == 0).sum()),
        "total_night_store_cost_inr": float(sn_grid["night_store_cost"].sum()),
        "early_morning_04_06_delivered_orders": early_morning_delivered,
        "early_morning_04_06_refund_rows_lagged": early_morning_refunds,
        "delivered_hour_band_counts": delivered_hour_band_counts,
        "date_range_delivered_min": str(delivered["created_at_ist"].min()),
        "date_range_delivered_max": str(delivered["created_at_ist"].max()),
        "date_range_refund_max": str(refunds["created_at_ist"].max()),
        "cost_sheet": cost_sheet,
    }
    (OUT_DIR / "dq_summary.json").write_text(json.dumps(dq_summary, indent=2))
    print("Pipeline complete! Summary:")
    for k in [
        "raw_total_rows", "raw_utc_rows", "exact_raw_duplicates",
        "duplicate_order_id_rows_removed", "duplicate_rows_test_overlap",
        "test_rows_removed_after_dedup", "after_test_removal_rows",
        "clean_delivered_rows", "clean_cancelled_rows", "clean_refunded_rows",
        "store_nights_expected", "store_nights_zero_orders",
    ]:
        print(f"  {k:36s}: {dq_summary[k]:,}")
    return dq_summary


if __name__ == "__main__":
    run_pipeline()
