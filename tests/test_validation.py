"""Automated validation & reconciliation test suite for Zippto Night Owl.

Runnable via EITHER:
    python -m unittest discover -s tests -v
OR:
    pytest -v

Covers all 12 required invariants plus synthetic zero-order store-night safety.
"""
from __future__ import annotations

import json
import sqlite3
import unittest
from pathlib import Path

import pandas as pd

from src.metrics import compute_margin_summary

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data" / "processed"
RAW_DIR = ROOT / "data" / "raw" / "extracted"
SQL_PATH = ROOT / "sql" / "12_questions.sql"

VALID_CITIES = {"Bengaluru", "Mumbai", "Gurugram", "Hyderabad"}


class TestZipptoValidation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.deliv = pd.read_parquet(DATA_DIR / "orders_delivered.parquet")
        cls.all_clean = pd.read_parquet(DATA_DIR / "orders_clean_all.parquet")
        cls.sn = pd.read_parquet(DATA_DIR / "store_nights.parquet")
        cls.ce = pd.read_parquet(DATA_DIR / "customers_exp.parquet")
        cls.results = json.loads((DATA_DIR / "analysis_results.json").read_text())
        cls.dq = json.loads((DATA_DIR / "dq_summary.json").read_text())

    # 1. No duplicate delivered order IDs
    def test_01_no_duplicate_delivered_order_ids(self):
        self.assertEqual(int(self.deliv["order_id"].duplicated().sum()), 0)
        self.assertEqual(int(self.all_clean["order_id"].duplicated().sum()), 0)

    # 2. No test orders in final delivered dataset
    def test_02_no_test_orders(self):
        self.assertEqual(int((self.deliv["customer_id"] == "C_TEST_QA").sum()), 0)
        self.assertEqual(int((self.deliv["gmv"] == 1.0).sum()), 0)
        self.assertEqual(int((self.all_clean["is_test"] == True).sum()), 0)  # noqa: E712

    # 3. Only valid standardized city names
    def test_03_valid_standardized_cities(self):
        self.assertEqual(set(self.deliv["city"].unique()), VALID_CITIES)
        self.assertEqual(set(self.all_clean["city"].unique()), VALID_CITIES)
        self.assertEqual(set(self.sn["city"].unique()), VALID_CITIES)

    # 4. All timestamps consistently represented in IST (no trailing 'Z', valid range)
    def test_04_timestamps_in_ist(self):
        self.assertFalse(self.deliv["created_at_ist_str"].str.endswith("Z").any())
        self.assertFalse(self.deliv["created_at_ist_str"].str.contains("T").any())
        self.assertEqual(int(self.deliv["created_at_ist"].isna().sum()), 0)
        self.assertGreaterEqual(self.deliv["order_date"].min(), "2026-08-03")
        self.assertLessEqual(self.deliv["order_date"].max(), "2026-11-22")

    # 5. No refund or cancelled rows in delivered-order dataset
    def test_05_no_refund_rows_in_delivered(self):
        self.assertEqual(set(self.deliv["status"].unique()), {"DELIVERED"})
        self.assertFalse(self.deliv["order_id"].str.endswith("-R").any())
        self.assertTrue((self.deliv["gmv"] > 0).all())

    # 6. Refunds correctly linked to original delivered orders
    def test_06_refunds_linked_to_base_orders(self):
        refs = self.all_clean[self.all_clean["status"] == "REFUNDED"].copy()
        refs["base_order_id"] = refs["order_id"].str.replace(r"-R$", "", regex=True)
        self.assertTrue(refs["base_order_id"].isin(self.deliv["order_id"]).all())
        self.assertEqual(int(refs["base_order_id"].duplicated().sum()), 0)
        self.assertTrue((refs["gmv"] < 0).all())
        self.assertAlmostEqual(
            float(-refs["gmv"].sum()),
            float(self.deliv["refund_gmv"].sum()),
            places=1,
        )

    # 7. Night means strictly 00:00-03:59:59 IST
    def test_07_night_window_definition(self):
        night_hours = set(self.deliv.loc[self.deliv["is_night"] == 1, "hour"].unique())
        day_hours = set(self.deliv.loc[self.deliv["is_night"] == 0, "hour"].unique())
        self.assertTrue(night_hours.issubset({0, 1, 2, 3}))
        self.assertTrue(day_hours.isdisjoint({0, 1, 2, 3}))

    # 8. Since-launch begins strictly at 2026-09-28 00:00 IST
    def test_08_since_launch_boundary(self):
        pre = self.deliv[self.deliv["is_post_launch"] == 0]
        post = self.deliv[self.deliv["is_post_launch"] == 1]
        self.assertLess(pre["created_at_ist_str"].max(), "2026-09-28 00:00:00")
        self.assertGreaterEqual(post["created_at_ist_str"].min(), "2026-09-28 00:00:00")
        # No night orders before launch
        self.assertEqual(int((pre["is_night"] == 1).sum()), 0)

    # 9. Contribution margin includes zero-order store-nights (synthetic proof + real data check!)
    def test_09_margin_includes_zero_order_store_nights(self):
        # Synthetic edge case: 1 active store-night with 2 orders + 1 zero-order store-night!
        syn_orders = pd.DataFrame([
            {"gmv": 500.0, "discount": 0.0, "delivery_fee": 25.0, "refund_gmv": 0.0,
             "rider_cost_per_order": 58.0, "packaging_cost": 7.0, "is_on_time": 1},
            {"gmv": 500.0, "discount": 0.0, "delivery_fee": 25.0, "refund_gmv": 0.0,
             "rider_cost_per_order": 58.0, "packaging_cost": 7.0, "is_on_time": 1},
        ])
        syn_sn = pd.DataFrame([
            {"store_id": "S1", "order_date": "2026-10-01", "night_store_cost": 2300.0, "night_orders": 2},
            {"store_id": "S2", "order_date": "2026-10-01", "night_store_cost": 2300.0, "night_orders": 0},
        ])
        res = compute_margin_summary(syn_orders, syn_sn, include_fixed_night_store_cost=True, gm_rate=0.22)
        # Per order var CM = 0.22*500 + 25 - 58 - 7 = 70. Total var CM = 140.
        # Total fixed cost MUST be 4600 (incl. zero-order S2!), so total CM = 140 - 4600 = -4460.
        self.assertEqual(res["zero_order_store_nights"], 1)
        self.assertAlmostEqual(res["fixed_night_store_cost_total"], 4600.0, places=6)
        self.assertAlmostEqual(res["fully_loaded_cm_total"], -4460.0, places=6)
        self.assertAlmostEqual(res["cm_per_order"], -2230.0, places=6)

        # Real data check: 896 store-nights = 16 stores * 56 nights
        self.assertEqual(len(self.sn), 896)
        self.assertAlmostEqual(float(self.sn["night_store_cost"].sum()), 896 * 2300.0, places=2)

    # 10. Python vs SQL reconciliation checks all PASS within tolerance
    def test_10_python_sql_reconciliation(self):
        recon = self.results.get("reconciliation", [])
        self.assertGreaterEqual(len(recon), 20)
        for row in recon:
            self.assertEqual(row["status"], "PASS", f"Failed recon row: {row}")
            self.assertLessEqual(row["abs_diff"], row["tolerance"])

        # Re-run Q06 directly against zippto.db if local DB exists
        db_path = DATA_DIR / "zippto.db"
        if db_path.exists():
            conn = sqlite3.connect(db_path)
            cnt = conn.execute("SELECT COUNT(*) FROM orders_clean WHERE status='DELIVERED'").fetchone()[0]
            sn_cost = conn.execute("SELECT SUM(night_store_cost) FROM store_nights").fetchone()[0]
            conn.close()
            self.assertEqual(int(cnt), len(self.deliv))
            self.assertAlmostEqual(float(sn_cost), float(self.sn["night_store_cost"].sum()), places=2)

    # 11. Dashboard summary outputs agree with validated analysis_results.json
    def test_11_answers_csv_agrees_with_results(self):
        ans = pd.read_csv(DATA_DIR / "answers_12.csv").set_index("id")
        self.assertEqual(len(ans), 12)
        self.assertIn("316,981", str(ans.loc["Q01", "answer"]))
        self.assertIn("-21.52", str(ans.loc["Q06", "answer"]))
        self.assertIn("Hyderabad", str(ans.loc["Q07", "answer"]))
        self.assertIn("3,702", str(ans.loc["Q10", "answer"]))
        self.assertIn("102,224", str(ans.loc["Q11", "answer"]))
        self.assertIn("14.85%", str(ans.loc["Q12", "answer"]))

    # 12. Experiment calculations use full 42,000 assigned-user population (ITT)
    def test_12_experiment_uses_assigned_user_population(self):
        self.assertEqual(len(self.ce), 42000)
        self.assertEqual(int(self.ce["customer_id"].duplicated().sum()), 0)
        rand = self.results["experiment"]["randomization"]
        self.assertEqual(rand["n_fd"] + rand["n_ctrl"], 42000)
        # Verify exact ITT night orders/user
        pn = self.deliv[(self.deliv["is_post_launch"] == 1) & (self.deliv["is_night"] == 1)]
        fd_o = int((pn["experiment_group"] == "free_delivery").sum())
        ct_o = int((pn["experiment_group"] == "control").sum())
        self.assertAlmostEqual(
            self.results["experiment"]["itt"]["night_orders_per_user"]["mean_fd"],
            fd_o / rand["n_fd"],
            places=8,
        )
        self.assertAlmostEqual(
            self.results["experiment"]["itt"]["night_orders_per_user"]["mean_ctrl"],
            ct_o / rand["n_ctrl"],
            places=8,
        )
        # Verify Holm-Bonferroni adjusted p-values exist and are >= raw p-values
        for w in self.results["experiment"]["weekly"]:
            self.assertIn("p_value_holm", w)
            self.assertGreaterEqual(w["p_value_holm"], w["p_value"] - 1e-12)

    # 13. Verify forecast contains no historical leakage & valid PI ordering
    def test_13_forecast_integrity(self):
        fdf = pd.read_csv(DATA_DIR / "forecast_4w.csv")
        hist = fdf[fdf["type"] == "actual"]
        fut = fdf[fdf["type"] == "forecast"]
        self.assertLessEqual(hist["order_date"].max(), "2026-11-22")
        self.assertGreaterEqual(fut["order_date"].min(), "2026-11-23")
        self.assertTrue((fut["pi95_low"] <= fut["forecast_orders"]).all())
        self.assertTrue((fut["forecast_orders"] <= fut["pi95_high"]).all())


    # 14. Early Morning (04-06 IST) check & complete hour_band partition
    def test_14_hour_band_partition_and_early_morning(self):
        self.assertEqual(int(self.deliv["hour_band"].isna().sum()), 0)
        self.assertEqual(int(self.deliv["hour_band"].value_counts().sum()), len(self.deliv))
        self.assertEqual(int(self.deliv["hour"].isin([4, 5]).sum()), 0)
        em_all = self.all_clean[self.all_clean["hour"].isin([4, 5])]
        self.assertEqual(set(em_all["status"].unique()), {"REFUNDED"})
        self.assertEqual(len(em_all), int(self.dq["early_morning_04_06_refund_rows_lagged"]))

    # 15. City-level contribution-margin reconciliation (Python vs store_nights vs SQL Q6/Q7)
    def test_15_city_level_cm_reconciliation(self):
        cmr = self.results.get("cm_reconciliation", [])
        self.assertEqual(len(cmr), 6)  # Overall Night, Overall Day, 4 cities
        for row in cmr:
            self.assertEqual(row["status"], "PASS")
            self.assertAlmostEqual(
                row["variable_contribution_total"] - row["fixed_night_store_cost_total"],
                row["fully_loaded_cm_total"],
                places=4,
            )
            self.assertAlmostEqual(
                row["fully_loaded_cm_total"] / row["delivered_orders"],
                row["fully_loaded_cm_per_order"],
                places=4,
            )
            self.assertLessEqual(abs(row["fully_loaded_cm_per_order"] - row["sql_cm_per_order"]), 0.01)

    # 16. Dashboard KPI & single-experiment-arm filter logic (no misallocated shared fixed cost!)
    def test_16_dashboard_kpi_and_arm_filter_logic(self):
        from src.metrics import compute_fixed_cost_for_slice
        all_cities = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
        all_bands = ["Night (00-04)", "Morning (06-12)", "Afternoon (12-17)", "Evening (17-22)", "Late Evening (22-24)"]
        post = self.deliv[self.deliv["is_post_launch"] == 1]

        # (a) Full post-launch -> exact ₹20,60,800 fixed cost
        fc_full, n_sn_full, _, sh_full = compute_fixed_cost_for_slice(
            self.deliv, post, self.sn, all_cities, "2026-09-28", "2026-11-22",
            True, all_bands, ["free_delivery", "control"],
        )
        self.assertFalse(sh_full)
        self.assertEqual(n_sn_full, 896)
        self.assertAlmostEqual(fc_full, 2060800.0, places=2)

        # (b) Day-only -> ₹0 fixed night store cost
        fc_day, n_sn_day, _, sh_day = compute_fixed_cost_for_slice(
            self.deliv, post[post["is_night"] == 0], self.sn, all_cities, "2026-09-28", "2026-11-22",
            False, ["Morning (06-12)"], ["free_delivery", "control"],
        )
        self.assertFalse(sh_day)
        self.assertEqual(n_sn_day, 0)
        self.assertEqual(fc_day, 0.0)

        # (c) Single city (Bengaluru) -> exact 224 * 2300 = ₹5,15,200
        fc_blr, n_sn_blr, _, sh_blr = compute_fixed_cost_for_slice(
            self.deliv, post[post["city"] == "Bengaluru"], self.sn, ["Bengaluru"], "2026-09-28", "2026-11-22",
            True, ["Night (00-04)"], ["free_delivery", "control"],
        )
        self.assertFalse(sh_blr)
        self.assertEqual(n_sn_blr, 224)
        self.assertAlmostEqual(fc_blr, 515200.0, places=2)

        # (d) Single experiment arm (control) -> does NOT charge shared fixed costs exclusively to control!
        fc_ctrl, n_sn_ctrl, note_ctrl, sh_ctrl = compute_fixed_cost_for_slice(
            self.deliv, post[post["experiment_group"] == "control"], self.sn, all_cities, "2026-09-28", "2026-11-22",
            True, ["Night (00-04)"], ["control"],
        )
        self.assertTrue(sh_ctrl)
        self.assertEqual(fc_ctrl, 0.0)
        self.assertEqual(n_sn_ctrl, 896)
        self.assertIn("NOT charged exclusively", note_ctrl)

    # 17. Multiple testing: Benjamini-Hochberg (FDR) & Holm-Bonferroni present and valid
    def test_17_multiple_testing_bh_and_holm(self):
        weekly = self.results["experiment"]["weekly"]
        self.assertEqual(len(weekly), 8)
        for w in weekly:
            self.assertEqual(w["outcome_type"], "Exploratory weekly comparison")
            self.assertGreaterEqual(w["p_value_bh"], w["p_value"] - 1e-12)
            self.assertLessEqual(w["p_value_bh"], 1.0 + 1e-12)
            self.assertGreaterEqual(w["p_value_holm"], w["p_value_bh"] - 1e-12)
            self.assertLessEqual(w["p_value_holm"], 1.0 + 1e-12)


if __name__ == "__main__":
    unittest.main()
