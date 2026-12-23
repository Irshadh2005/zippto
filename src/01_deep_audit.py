"""Second-pass deep audit: duplicates, timestamps, refunds, test orders, store/city consistency, outliers."""
from pathlib import Path
import pandas as pd
import numpy as np

RAW = Path("data/raw/extracted")
orders = pd.read_csv(RAW / "orders.csv", low_memory=False)
customers = pd.read_csv(RAW / "customers.csv", low_memory=False)
stores = pd.read_csv(RAW / "stores.csv")
riders = pd.read_csv(RAW / "riders.csv")
exp = pd.read_csv(RAW / "experiment_assignment.csv", low_memory=False)

CITY_MAP = {
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
    "mumbai": "Mumbai", "bombay": "Mumbai",
    "gurugram": "Gurugram", "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad", "hyd": "Hyderabad",
}

print("=" * 80)
print("1. SOURCE_SYSTEM vs TIMESTAMP FORMAT")
has_z = orders["created_at"].str.endswith("Z")
has_t = orders["created_at"].str.contains("T")
print(pd.crosstab([orders["source_system"], has_t], has_z, margins=True))
print("\nSample created_at by source_system:")
for ss in orders["source_system"].unique():
    print(f"  {ss}: {orders.loc[orders['source_system']==ss, 'created_at'].head(5).tolist()}")
print("\nAny created_at with offset (+ or - after date)?")
print(orders["created_at"].str.contains(r"\+\d{2}:?\d{2}$|-\d{2}:?\d{2}$").sum())
print("Created_at length distribution:")
print(orders["created_at"].str.len().value_counts().sort_index().to_dict())

print("\n" + "=" * 80)
print("2. TEST ORDERS CHECK")
print(pd.crosstab(orders["is_test"], orders["customer_id"] == "C_TEST_QA", margins=True))
print("Test orders by status:", orders.loc[orders["is_test"], "status"].value_counts().to_dict())
print("Test orders by source_system:", orders.loc[orders["is_test"], "source_system"].value_counts().to_dict())
print("Test orders gmv summary:", orders.loc[orders["is_test"], "gmv"].describe().to_dict())
print("Test orders duplicate order_ids:", orders.loc[orders["is_test"], "order_id"].duplicated().sum())

print("\n" + "=" * 80)
print("3. CITY MAPPING & CROSS-TABLE CONSISTENCY")
orders["city_clean"] = orders["city"].str.strip().str.lower().map(CITY_MAP)
print("Unmapped cities:", orders["city_clean"].isna().sum())
orders_m = orders.merge(stores.rename(columns={"city": "store_city"}), on="store_id", how="left")
orders_m = orders_m.merge(riders.rename(columns={"city": "rider_city"}), on="rider_id", how="left")
orders_m = orders_m.merge(customers.rename(columns={"city": "cust_city"}), on="customer_id", how="left")
print("city_clean != store_city:", (orders_m["city_clean"] != orders_m["store_city"]).sum())
print("city_clean != rider_city:", (orders_m["city_clean"] != orders_m["rider_city"]).sum())
non_test = ~orders_m["is_test"]
print("city_clean != cust_city (non-test):", (orders_m.loc[non_test, "city_clean"] != orders_m.loc[non_test, "cust_city"]).sum())

print("\n" + "=" * 80)
print("4. TIMESTAMP PARSING TO IST")
# Parse UTC rows (source_system == 'legacy_pos') and IST rows ('app')
ts_ist = pd.Series(pd.NaT, index=orders.index, dtype="datetime64[ns]")
mask_utc = orders["source_system"] == "legacy_pos"
ts_utc_parsed = pd.to_datetime(orders.loc[mask_utc, "created_at"], utc=True)
ts_ist.loc[mask_utc] = (ts_utc_parsed.dt.tz_convert("Asia/Kolkata")).dt.tz_localize(None)
ts_app_parsed = pd.to_datetime(orders.loc[~mask_utc, "created_at"])
ts_ist.loc[~mask_utc] = ts_app_parsed

orders["ts_ist"] = ts_ist
print("Any NaT after parsing:", orders["ts_ist"].isna().sum())
print("Min ts_ist:", orders["ts_ist"].min())
print("Max ts_ist:", orders["ts_ist"].max())
print("Count raw UTC rows (source_system == 'legacy_pos'):", mask_utc.sum())
print("Count raw UTC rows with 'Z':", has_z.sum())
print("UTC rows by status:", orders.loc[mask_utc, "status"].value_counts().to_dict())
print("UTC rows in is_test=True:", (mask_utc & orders["is_test"]).sum())

# Check how many rows change night/day classification when converted UTC -> IST!
raw_hour = pd.to_datetime(orders.loc[mask_utc, "created_at"].str.replace("Z", "", regex=False).str.replace("T", " ", regex=False)).dt.hour
ist_hour = orders.loc[mask_utc, "ts_ist"].dt.hour
raw_is_night = raw_hour < 4
ist_is_night = ist_hour < 4
print(f"\nUTC rows wrongly classified as night if NOT converted: {(raw_is_night & ~ist_is_night).sum():,}")
print(f"UTC rows wrongly classified as day   if NOT converted: {(~raw_is_night & ist_is_night).sum():,}")
print(f"Total UTC rows flipping night/day: {(raw_is_night != ist_is_night).sum():,}")

# Also check rows crossing Sept 28 launch boundary!
launch = pd.Timestamp("2026-09-28 00:00:00")
raw_dt_utc = pd.to_datetime(orders.loc[mask_utc, "created_at"].str.replace("Z", "", regex=False).str.replace("T", " ", regex=False))
print(f"UTC rows crossing launch boundary (raw < launch, IST >= launch): {((raw_dt_utc < launch) & (orders.loc[mask_utc, 'ts_ist'] >= launch)).sum():,}")

print("\n" + "=" * 80)
print("5. DUPLICATES DEEP DIVE")
print(f"Total raw rows: {len(orders):,}")
print(f"Exact raw duplicates (all 15 cols): {orders.duplicated().sum():,}")
print(f"Unique order_id across ALL raw rows: {orders['order_id'].nunique():,}")
print(f"Total duplicate order_id rows (len - nunique): {len(orders) - orders['order_id'].nunique():,}")
print(f"Unique order_id among is_test=False: {orders.loc[~orders['is_test'], 'order_id'].nunique():,}")
print(f"Duplicate order_id rows among is_test=False: {(~orders['is_test']).sum() - orders.loc[~orders['is_test'], 'order_id'].nunique():,}")
print(f"Duplicate order_id rows among is_test=True: {orders['is_test'].sum() - orders.loc[orders['is_test'], 'order_id'].nunique():,}")

# After normalizing city_clean and ts_ist, check if duplicate order_ids differ on ANY core field
core_cols = ["order_id", "customer_id", "store_id", "rider_id", "city_clean", "ts_ist",
             "status", "gmv", "discount", "delivery_fee", "promo_code", "promised_minutes", "delivered_minutes", "is_test"]
print(f"Exact duplicates after normalizing city_clean & ts_ist (excluding source_system): {orders.duplicated(subset=core_cols).sum():,}")
diff_after_norm = len(orders) - orders['order_id'].nunique() - orders.duplicated(subset=core_cols).sum()
print(f"Remaining non-exact duplicate order_ids after normalizing city_clean & ts_ist: {diff_after_norm:,}")
if diff_after_norm > 0:
    dmask = orders.duplicated(subset=["order_id"], keep=False) & ~orders.duplicated(subset=core_cols, keep=False)
    sample_ids = orders.loc[dmask, "order_id"].unique()[:10]
    print(orders[orders["order_id"].isin(sample_ids)].sort_values("order_id")[["order_id", "city", "created_at", "ts_ist", "source_system", "status", "gmv", "discount", "delivery_fee", "delivered_minutes"]].to_string())

# Breakdown of duplicate order_id rows by status
print("\nDuplicate order_id rows (keep='first') by status:")
print(orders.loc[orders.duplicated(subset=["order_id"], keep="first"), "status"].value_counts().to_dict())
print("Duplicate order_id rows (keep='first', non-test) by status:")
nt = orders.loc[~orders["is_test"]]
print(nt.loc[nt.duplicated(subset=["order_id"], keep="first"), "status"].value_counts().to_dict())
print("Duplicate order_id rows (keep='first') by source_system:")
print(orders.loc[orders.duplicated(subset=["order_id"], keep="first"), "source_system"].value_counts().to_dict())

# Check duplicate order_id where one copy is legacy_pos and one is app
dup_grp = orders[orders.duplicated(subset=["order_id"], keep=False)].groupby("order_id")
has_both_ss = (dup_grp["source_system"].nunique() > 1).sum()
has_multi_city = (dup_grp["city"].nunique() > 1).sum()
print(f"\nDuplicate order_id groups with both source_systems (UTC+IST): {has_both_ss:,}")
print(f"Duplicate order_id groups with >1 raw city spelling: {has_multi_city:,}")
print(f"Duplicate order_id groups (total unique order_ids duplicated): {dup_grp.ngroups:,}")
print("Wait — check UTC count on deduped vs raw!")
dedup = orders.drop_duplicates(subset=["order_id"], keep="first")
print(f"  UTC rows in raw: {mask_utc.sum():,}")
print(f"  UTC rows if deduped keeping app first: {((orders.sort_values('source_system').drop_duplicates('order_id', keep='first'))['source_system']=='legacy_pos').sum():,}")

# Also check if any exact duplicate order_id rows are duplicated 3+ times
print("Multiplicity of order_id:", orders["order_id"].value_counts().value_counts().sort_index().to_dict())

print("\n" + "=" * 80)
print("6. REFUNDS AUDIT")
dedup_nt = orders.drop_duplicates(subset=["order_id"], keep="first")
dedup_nt = dedup_nt[~dedup_nt["is_test"]].copy()
dedup_nt["city_clean"] = dedup_nt["city"].str.strip().str.lower().map(CITY_MAP)

ref = dedup_nt[dedup_nt["status"] == "REFUNDED"].copy()
ref["base_order_id"] = ref["order_id"].str.replace(r"-R$", "", regex=True)
print(f"Total unique non-test REFUNDED rows: {len(ref):,}")
print(f"All REFUNDED order_ids end with '-R': {ref['order_id'].str.endswith('-R').all()}")
print(f"All REFUNDED gmv < 0: {(ref['gmv'] < 0).all()}  | min={ref['gmv'].min()}, max={ref['gmv'].max()}")
print(f"Any REFUNDED discount != 0: {(ref['discount'] != 0).sum()}")
print(f"Any REFUNDED delivery_fee != 0: {(ref['delivery_fee'] != 0).sum()}")
print(f"Any REFUNDED delivered_minutes notna: {ref['delivered_minutes'].notna().sum()}")

base = dedup_nt[dedup_nt["status"] != "REFUNDED"][["order_id", "status", "gmv", "discount", "delivery_fee", "ts_ist", "store_id", "city_clean", "customer_id"]].rename(
    columns={"order_id": "base_order_id", "status": "base_status", "gmv": "base_gmv", "discount": "base_discount",
             "delivery_fee": "base_delivery_fee", "ts_ist": "base_ts_ist", "store_id": "base_store_id",
             "city_clean": "base_city", "customer_id": "base_cust"}
)
rm = ref.merge(base, on="base_order_id", how="left")
print("Refund matched base_status:", rm["base_status"].value_counts(dropna=False).to_dict())
rm["ratio"] = (-rm["gmv"]) / rm["base_gmv"]
print("Refund ratio (-refund_gmv / base_gmv) percentiles:")
print(rm["ratio"].describe(percentiles=[0.01, 0.1, 0.25, 0.5, 0.75, 0.9, 0.99]).to_string())
print(f"Full refunds (ratio ~= 1.0): {(rm['ratio'].round(4) == 1.0).sum():,}")
print(f"Partial refunds (ratio < 1.0): {(rm['ratio'].round(4) < 1.0).sum():,}")
print(f"Over-refunds (ratio > 1.0): {(rm['ratio'].round(4) > 1.0).sum():,}")
rm["lag_min"] = (rm["ts_ist"] - rm["base_ts_ist"]).dt.total_seconds() / 60.0
print("Refund lag (minutes after base order) percentiles:")
print(rm["lag_min"].describe(percentiles=[0.01, 0.1, 0.5, 0.9, 0.99]).to_string())
base_night = rm["base_ts_ist"].dt.hour < 4
ref_night = rm["ts_ist"].dt.hour < 4
print(f"Refunds crossing night/day boundary (base != refund hour band): {(base_night != ref_night).sum():,}")
print(f"  base day, refund night: {(~base_night & ref_night).sum():,}")
print(f"  base night, refund day: {(base_night & ~ref_night).sum():,}")
base_post = rm["base_ts_ist"] >= launch
ref_post = rm["ts_ist"] >= launch
print(f"Refunds crossing launch boundary: {(base_post != ref_post).sum():,}")
print("Any base_store_id != ref store_id:", (rm["store_id"] != rm["base_store_id"]).sum())
print("Any base_order_id refunded >1 time:", rm["base_order_id"].duplicated().sum())

print("\n" + "=" * 80)
print("7. DELIVERED & CANCELLED SANITY CHECK")
deliv = dedup_nt[dedup_nt["status"] == "DELIVERED"].copy()
canc = dedup_nt[dedup_nt["status"] == "CANCELLED"].copy()
print(f"Unique non-test DELIVERED: {len(deliv):,}")
print(f"Unique non-test CANCELLED: {len(canc):,}")
print(f"Unique non-test REFUNDED:  {len(ref):,}")
print(f"Total unique non-test:     {len(dedup_nt):,}")
print(f"DELIVERED with gmv <= 0: {(deliv['gmv'] <= 0).sum()}")
print(f"DELIVERED with discount < 0 or > gmv: {((deliv['discount'] < 0) | (deliv['discount'] > deliv['gmv'])).sum()}")
print(f"DELIVERED with delivery_fee < 0: {(deliv['delivery_fee'] < 0).sum()}")
print(f"DELIVERED with delivered_minutes NaN or <= 0: {(deliv['delivered_minutes'].isna() | (deliv['delivered_minutes'] <= 0)).sum()}")
print(f"DELIVERED promised_minutes values: {deliv['promised_minutes'].value_counts().sort_index().to_dict()}")
print(f"CANCELLED with delivered_minutes notna: {canc['delivered_minutes'].notna().sum()}")

# Check night orders and night_enabled stores!
deliv_s = deliv.merge(stores[["store_id", "night_enabled"]], on="store_id", how="left")
deliv_s["is_night"] = deliv_s["ts_ist"].dt.hour < 4
deliv_s["is_post"] = deliv_s["ts_ist"] >= launch
print("\nDELIVERED by (is_post, is_night, night_enabled):")
print(deliv_s.groupby(["is_post", "is_night", "night_enabled"]).size().to_string())

print("\nDELIVERED by week (starting 2026-08-03):")
start = pd.Timestamp("2026-08-03 00:00:00")
deliv_s["week"] = ((deliv_s["ts_ist"] - start).dt.days // 7) + 1
print(deliv_s.groupby(["week", "is_night"]).size().unstack(fill_value=0).to_string())

print("\nPromo codes by (is_post, is_night):")
print(deliv_s.groupby(["is_post", "is_night", deliv_s["promo_code"].fillna("NONE")]).size().to_string())

print("\nDelivery fee values by (is_post, is_night):")
print(deliv_s.groupby(["is_post", "is_night", "delivery_fee"]).size().to_string())

print("\nHour distribution of DELIVERED pre-launch vs post-launch:")
print(deliv_s.groupby([deliv_s["ts_ist"].dt.hour, "is_post"]).size().unstack(fill_value=0).to_string())
