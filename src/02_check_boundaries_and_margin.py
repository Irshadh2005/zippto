"""Verify date boundaries, zero-order store-nights, refund nuances, and experiment integrity."""
from pathlib import Path
import json
import pandas as pd
import numpy as np

RAW = Path("data/raw/extracted")
orders = pd.read_csv(RAW / "orders.csv", low_memory=False)
customers = pd.read_csv(RAW / "customers.csv", low_memory=False)
stores = pd.read_csv(RAW / "stores.csv")
riders = pd.read_csv(RAW / "riders.csv")
exp = pd.read_csv(RAW / "experiment_assignment.csv", low_memory=False)
rider_cost = pd.read_csv(RAW / "cost_rider_by_hour.csv")
cost_sheet = json.loads((RAW / "cost_sheet.json").read_text())

CITY_MAP = {
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
    "mumbai": "Mumbai", "bombay": "Mumbai",
    "gurugram": "Gurugram", "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad", "hyd": "Hyderabad",
}

# Normalize city & timestamp
orders["city_clean"] = orders["city"].str.strip().str.lower().map(CITY_MAP)
mask_utc = orders["source_system"] == "legacy_pos"
ts_ist = pd.Series(pd.NaT, index=orders.index, dtype="datetime64[ns]")
ts_ist.loc[mask_utc] = pd.to_datetime(orders.loc[mask_utc, "created_at"], utc=True).dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
ts_ist.loc[~mask_utc] = pd.to_datetime(orders.loc[~mask_utc, "created_at"])
orders["ts_ist"] = ts_ist

# Deduplicate by order_id (preferring 'app' when both exist doesn't affect any core field, checked = 0 diffs)
orders_dedup = orders.sort_values(["order_id", "source_system"]).drop_duplicates("order_id", keep="first").copy()
orders_clean = orders_dedup[~orders_dedup["is_test"]].copy()

# Check max dates by status
print("MAX ts_ist by status:")
print(orders_clean.groupby("status")["ts_ist"].agg(["min", "max", "count"]).to_string())

# Delivered orders
deliv = orders_clean[orders_clean["status"] == "DELIVERED"].copy()
deliv["order_date"] = deliv["ts_ist"].dt.date
deliv["hour"] = deliv["ts_ist"].dt.hour
deliv["is_night"] = deliv["hour"] < 4
launch = pd.Timestamp("2026-09-28 00:00:00")
deliv["is_post"] = deliv["ts_ist"] >= launch
start = pd.Timestamp("2026-08-03 00:00:00")
deliv["week"] = ((deliv["ts_ist"] - start).dt.days // 7) + 1

# Refunds linked by base order_id
ref = orders_clean[orders_clean["status"] == "REFUNDED"].copy()
ref["base_order_id"] = ref["order_id"].str.replace(r"-R$", "", regex=True)
ref_agg = ref.groupby("base_order_id", as_index=False)["gmv"].sum().rename(columns={"base_order_id": "order_id", "gmv": "refund_gmv_neg"})
deliv = deliv.merge(ref_agg, on="order_id", how="left")
deliv["refund_gmv"] = (-deliv["refund_gmv_neg"].fillna(0.0))
deliv["net_gmv"] = deliv["gmv"] - deliv["refund_gmv"]

# Store & experiment & rider cost
deliv = deliv.merge(stores[["store_id", "night_enabled"]], on="store_id", how="left")
deliv = deliv.merge(exp[["customer_id", "experiment_group"]], on="customer_id", how="left")
deliv = deliv.merge(rider_cost, on="hour", how="left")
deliv["packaging_cost"] = cost_sheet["packaging_cost_per_order"]
gm_rate = cost_sheet["gross_margin_on_goods"]

# Check experiment_group vs delivery_fee
print("\nPOST-LAUNCH NIGHT delivery_fee x experiment_group:")
post = deliv[deliv["is_post"]].copy()
post_night = post[post["is_night"]].copy()
print(pd.crosstab(post_night["experiment_group"], post_night["delivery_fee"], margins=True))

print("\nPOST-LAUNCH DAY delivery_fee x experiment_group:")
print(pd.crosstab(post.loc[~post["is_night"], "experiment_group"], post.loc[~post["is_night"], "delivery_fee"], margins=True))

# Check store-nights with 0 orders!
night_stores = stores.loc[stores["night_enabled"], ["store_id", "city"]].copy()
night_dates = pd.date_range("2026-09-28", "2026-11-22", freq="D").date
print(f"\nNumber of nights since launch (2026-09-28 to 2026-11-22): {len(night_dates)}")
print(f"Number of night-enabled stores: {len(night_stores)}")
print(f"Total expected store-nights: {len(night_dates) * len(night_stores)}")

sn_orders = post_night.groupby(["store_id", "order_date"]).size().reset_index(name="n_orders")
full_grid = pd.MultiIndex.from_product([night_stores["store_id"], night_dates], names=["store_id", "order_date"]).to_frame(index=False)
full_grid = full_grid.merge(night_stores, on="store_id", how="left").merge(sn_orders, on=["store_id", "order_date"], how="left")
full_grid["n_orders"] = full_grid["n_orders"].fillna(0).astype(int)
zero_sn = full_grid[full_grid["n_orders"] == 0]
print(f"Observed store-nights with >=1 order: {(full_grid['n_orders'] > 0).sum()}")
print(f"Store-nights with ZERO orders: {len(zero_sn)}")
if len(zero_sn) > 0:
    print("Zero-order store-nights by city:")
    print(zero_sn["city"].value_counts().to_string())
    print("Zero-order store-nights by store_id:")
    print(zero_sn["store_id"].value_counts().to_string())
print("\nStore-nights order count distribution by city:")
print(full_grid.groupby("city")["n_orders"].describe().to_string())

# Print night orders by city & week
print("\nNight orders by city:")
print(post_night["city_clean"].value_counts().to_string())

# Check net_rev and margin definitions!
# Per cost_sheet.json:
# "Net revenue = 22% of (GMV - discount) + delivery fee. Night store cost applies to night-enabled stores for every night (00:00-04:00 IST) since launch, spread over that store-night's orders."
post["net_rev"] = gm_rate * (post["gmv"] - post["discount"]) + post["delivery_fee"]
post["var_cost"] = post["rider_cost_per_order"] + post["packaging_cost"]
post["cm_before_store"] = post["net_rev"] - post["var_cost"]

# Also check variant WITH refunds deducted from GMV before gross margin (just to compare magnitude!)
post["net_rev_ex_refund"] = gm_rate * (post["gmv"] - post["refund_gmv"] - post["discount"]) + post["delivery_fee"]
post["cm_before_store_ex_refund"] = post["net_rev_ex_refund"] - post["var_cost"]

total_night_store_cost = len(full_grid) * cost_sheet["night_store_cost_per_store_per_night_inr"]
print(f"\nTotal night store cost (896 store-nights x Rs 2,300): Rs {total_night_store_cost:,.2f}")
print(f"Total night orders: {post['is_night'].sum():,}")
print(f"Avg night store cost per night order (incl. zero-order store-nights): Rs {total_night_store_cost / post['is_night'].sum():.4f}")

# Check difference if zero-order store-nights were excluded
obs_sn = (full_grid["n_orders"] > 0).sum()
print(f"If zero-order store-nights excluded ({obs_sn} x 2300 / n): Rs {obs_sn * 2300 / post['is_night'].sum():.4f}")

print("\n=== MARGIN PER ORDER (cost_sheet.json exact formula: 0.22*(GMV - discount) + fee - rider - pkg - store) ===")
for label, grp in [("NIGHT", post[post["is_night"]]), ("DAY", post[~post["is_night"]])]:
    n = len(grp)
    store_c = total_night_store_cost if label == "NIGHT" else 0.0
    cm = (grp["cm_before_store"].sum() - store_c) / n
    cm_ex_ref = (grp["cm_before_store_ex_refund"].sum() - store_c) / n
    print(f"  {label:5s} (n={n:>7,}): GMV/ord={grp['gmv'].mean():.2f}, Disc/ord={grp['discount'].mean():.2f}, Fee/ord={grp['delivery_fee'].mean():.2f}, NetRev/ord={grp['net_rev'].mean():.2f}, Rider/ord={grp['rider_cost_per_order'].mean():.2f}, Pkg/ord={grp['packaging_cost'].mean():.2f}, Store/ord={store_c/n:.2f} | CM/ord={cm:.2f} | CM_ex_refund/ord={cm_ex_ref:.2f}")

print("\n=== NIGHT MARGIN BY CITY (incl. zero-order store-nights) ===")
for city in ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]:
    grp = post[post["is_night"] & (post["city_clean"] == city)]
    n = len(grp)
    n_sn = len(full_grid[full_grid["city"] == city])
    store_c = n_sn * 2300.0
    cm = (grp["cm_before_store"].sum() - store_c) / n
    cm_ex_ref = (grp["cm_before_store_ex_refund"].sum() - store_c) / n
    zero_c = (full_grid[full_grid["city"] == city]["n_orders"] == 0).sum()
    print(f"  {city:10s} (n={n:>6,}, sn={n_sn}, zero_sn={zero_c:>3d}): GMV/ord={grp['gmv'].mean():.2f}, NetRev={grp['net_rev'].mean():.2f}, Rider={grp['rider_cost_per_order'].mean():.2f}, Store/ord={store_c/n:.2f} | CM/ord={cm:.2f} | CM_ex_ref={cm_ex_ref:.2f}")

print("\n=== CHECK REFUND RATE: linked by base order_id vs naive timestamp ===")
for label, m in [("NIGHT", post["is_night"]), ("DAY", ~post["is_night"])]:
    g = post[m]
    print(f"  {label:5s} (linked by order_id): refund_gmv={g['refund_gmv'].sum():,.2f} / gmv={g['gmv'].sum():,.2f} = {100*g['refund_gmv'].sum()/g['gmv'].sum():.4f}%")

# Naive (if someone filtered refunds by created_at >= launch and hour < 4)
ref_post_naive = ref[ref["ts_ist"] >= launch]
for label, m in [("NIGHT", ref_post_naive["ts_ist"].dt.hour < 4), ("DAY", ref_post_naive["ts_ist"].dt.hour >= 4)]:
    g_ord = post[post["is_night"] if label == "NIGHT" else ~post["is_night"]]
    rg = -ref_post_naive.loc[m, "gmv"].sum()
    print(f"  {label:5s} (NAIVE by refund ts):  refund_gmv={rg:,.2f} / gmv={g_ord['gmv'].sum():,.2f} = {100*rg/g_ord['gmv'].sum():.4f}%")
    
print("\n=== CHECK EXPERIMENT RANDOMISATION & Q12 ===")
print("Assigned users:", exp["experiment_group"].value_counts().to_dict())
night_per_user = post_night.groupby("experiment_group").size() / exp["experiment_group"].value_counts()
print("Night orders per assigned user:")
print(night_per_user.to_string())
lift = (night_per_user["free_delivery"] - night_per_user["control"]) / night_per_user["control"] * 100
print(f"Lift: {lift:.4f}%")

# Check SRM (Sample Ratio Mismatch)
from scipy import stats
n_fd = (exp["experiment_group"] == "free_delivery").sum()
n_ctrl = (exp["experiment_group"] == "control").sum()
chi2_srm, p_srm = stats.chisquare([n_fd, n_ctrl], [len(exp)/2, len(exp)/2])
print(f"SRM check: fd={n_fd}, ctrl={n_ctrl}, chi2={chi2_srm:.4f}, p={p_srm:.4f}")

# Check balance across city and signup date
cust_exp = customers.merge(exp, on="customer_id")
ct_city = pd.crosstab(cust_exp["city"], cust_exp["experiment_group"])
chi2_city, p_city, _, _ = stats.chi2_contingency(ct_city)
print(f"City balance chi2={chi2_city:.4f}, p={p_city:.4f}")
print(ct_city.to_string())

# Pre-launch balance (weeks 1-8 orders & GMV per assigned user)
pre = deliv[~deliv["is_post"]]
pre_u = pre.groupby("customer_id").agg(pre_orders=("order_id", "count"), pre_gmv=("gmv", "sum"))
ce_pre = cust_exp.merge(pre_u, on="customer_id", how="left").fillna({"pre_orders": 0, "pre_gmv": 0.0})
for col in ["pre_orders", "pre_gmv"]:
    a = ce_pre.loc[ce_pre["experiment_group"] == "free_delivery", col]
    b = ce_pre.loc[ce_pre["experiment_group"] == "control", col]
    t, p = stats.ttest_ind(a, b, equal_var=False)
    print(f"Pre-launch {col:10s}: fd={a.mean():.4f}, ctrl={b.mean():.4f}, diff={a.mean()-b.mean():.4f}, p={p:.4f}")
