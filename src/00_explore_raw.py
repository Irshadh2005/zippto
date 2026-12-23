"""Deep exploratory audit of all raw Zippto Night Owl CSVs."""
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

print("=" * 80)
print("SHAPES")
for name, df in [("orders", orders), ("customers", customers), ("stores", stores),
                 ("riders", riders), ("experiment_assignment", exp)]:
    print(f"  {name:24s}: {df.shape[0]:>8,} rows x {df.shape[1]} cols  | cols={list(df.columns)}")

print("\n" + "=" * 80)
print("ORDERS HEAD & DTYPES")
print(orders.dtypes)
print(orders.head(8).to_string())

print("\n" + "=" * 80)
print("ORDERS NULLS")
print(orders.isna().sum())

print("\n" + "=" * 80)
print("ORDERS CATEGORICAL VALUE COUNTS")
for col in ["city", "status", "source_system", "promo_code"]:
    if col in orders.columns:
        print(f"\n--- {col} (nunique={orders[col].nunique(dropna=False)}) ---")
        print(orders[col].value_counts(dropna=False).to_string())

print("\n" + "=" * 80)
print("OTHER STRING / FLAG COLUMNS SAMPLE")
for col in orders.columns:
    if col not in ["order_id", "customer_id", "store_id", "rider_id", "order_ts", "placed_at",
                   "timestamp", "created_at", "city", "status", "source_system", "promo_code",
                   "gmv", "gmv_inr", "discount", "discount_inr", "delivery_fee", "delivery_fee_inr",
                   "promised_minutes", "delivered_minutes", "promised_min", "delivered_min"]:
        if orders[col].nunique(dropna=False) <= 30:
            print(f"\n--- {col} (nunique={orders[col].nunique(dropna=False)}) ---")
            print(orders[col].value_counts(dropna=False).to_string())

print("\n" + "=" * 80)
print("NUMERIC DESCRIPTIVES (orders)")
num_cols = orders.select_dtypes(include=[np.number]).columns.tolist()
print(orders[num_cols].describe(percentiles=[0.001, 0.01, 0.05, 0.5, 0.95, 0.99, 0.999]).T.to_string())

print("\n" + "=" * 80)
print("DUPLICATES CHECK (orders)")
print(f"Total rows: {len(orders):,}")
print(f"Exact duplicate rows: {orders.duplicated().sum():,}")
print(f"Unique order_id: {orders['order_id'].nunique(dropna=False):,}")
print(f"Duplicate (order_id, status) rows: {orders.duplicated(subset=['order_id', 'status']).sum():,}")
print(f"Duplicate order_id count (>1 row per order_id): {(orders['order_id'].value_counts() > 1).sum():,}")
print("Distribution of row counts per order_id:")
print(orders['order_id'].value_counts().value_counts().sort_index().to_string())

# Show sample duplicate order_ids by status combination
vc = orders['order_id'].value_counts()
dup_ids = vc[vc > 1].index
dup_df = orders[orders['order_id'].isin(dup_ids)].sort_values('order_id')
status_combos = dup_df.groupby('order_id')['status'].apply(lambda s: "|".join(sorted(s.astype(str)))).value_counts()
print("\nStatus combos for order_ids appearing >1 time:")
print(status_combos.to_string())

print("\nSample exact duplicates:")
exact_dup_ids = orders[orders.duplicated(keep=False)].sort_values('order_id')['order_id'].unique()[:5]
print(orders[orders['order_id'].isin(exact_dup_ids)].sort_values('order_id').to_string())

print("\nSample same-(order_id,status) non-exact duplicates:")
same_st_dup = orders[orders.duplicated(subset=['order_id', 'status'], keep=False) & ~orders.duplicated(keep=False)]
print(f"Count of rows in same-(order_id,status) non-exact dups: {len(same_st_dup):,}")
if len(same_st_dup) > 0:
    sample_ids = same_st_dup['order_id'].unique()[:5]
    print(orders[orders['order_id'].isin(sample_ids)].sort_values('order_id').to_string())

print("\nSample REFUNDED order_ids (both rows):")
ref_ids = orders[orders['status'].astype(str).str.upper().str.contains('REFUND', na=False)]['order_id'].unique()[:5]
print(orders[orders['order_id'].isin(ref_ids)].sort_values('order_id').to_string())

print("\n" + "=" * 80)
print("TEST ORDERS / SUSPICIOUS IDS CHECK")
for col in ['customer_id', 'store_id', 'rider_id', 'order_id']:
    if col in orders.columns:
        s = orders[col].astype(str)
        mask_test = s.str.contains('test|qa|demo|dummy|bot|internal|staff|emp', case=False, na=False)
        print(f"  {col}: {mask_test.sum():,} rows matching test/qa/demo/dummy/bot/internal/staff/emp")
        if mask_test.sum() > 0:
            print(f"    samples: {s[mask_test].value_counts().head(10).to_dict()}")

print("\n" + "=" * 80)
print("CUSTOMERS CHECK")
print(customers.head(5).to_string())
print(customers.isna().sum())
print(f"Unique customer_id: {customers['customer_id'].nunique()} / {len(customers)}")
for col in customers.columns:
    if customers[col].nunique(dropna=False) <= 20:
        print(f"  customers.{col}: {customers[col].value_counts(dropna=False).to_dict()}")

# Check if any customer_id in customers looks like test
for col in customers.columns:
    if customers[col].dtype == object:
        m = customers[col].astype(str).str.contains('test|qa|demo|dummy|internal|staff|emp', case=False, na=False)
        if m.sum() > 0:
            print(f"  customers.{col} matches test/qa/demo/internal/staff/emp: {m.sum()} rows, values={customers.loc[m, col].value_counts().head(10).to_dict()}")

print("\n" + "=" * 80)
print("EXPERIMENT ASSIGNMENT CHECK")
print(exp.head(5).to_string())
print(exp.isna().sum())
print(f"Unique customer_id: {exp['customer_id'].nunique()} / {len(exp)}")
for col in exp.columns:
    if exp[col].nunique(dropna=False) <= 20:
        print(f"  exp.{col}: {exp[col].value_counts(dropna=False).to_dict()}")

print("\n" + "=" * 80)
print("STORES / RIDERS JOIN INTEGRITY")
print(f"Order store_ids not in stores: {(~orders['store_id'].isin(stores['store_id'])).sum():,} | values={orders.loc[~orders['store_id'].isin(stores['store_id']), 'store_id'].value_counts().head(10).to_dict()}")
print(f"Order rider_ids not in riders: {(~orders['rider_id'].isin(riders['rider_id'])).sum():,} | values={orders.loc[~orders['rider_id'].isin(riders['rider_id']), 'rider_id'].value_counts().head(10).to_dict()}")
print(f"Order customer_ids not in customers: {(~orders['customer_id'].isin(customers['customer_id'])).sum():,} | values={orders.loc[~orders['customer_id'].isin(customers['customer_id']), 'customer_id'].value_counts().head(10).to_dict()}")
print(f"Order customer_ids not in exp: {(~orders['customer_id'].isin(exp['customer_id'])).sum():,} | unique={orders.loc[~orders['customer_id'].isin(exp['customer_id']), 'customer_id'].nunique():,}")
