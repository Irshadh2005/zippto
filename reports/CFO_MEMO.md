# CFO Memo — Zippto Night Owl

**To:** CFO & VP Growth  
**From:** Analytics  
**Date:** December 2026  
**Scope:** Weeks 9–16 post-launch (Sep 28 – Nov 22, 2026 IST · 173,726 delivered orders · 29,343 night orders · 16 night-enabled stores)

---

## Decision: **Keep & Fix** — Narrow to Bengaluru + Mumbai and End Free Delivery

Do **not** shut down Night Owl everywhere, and do **not** continue waiving the ₹25 night delivery fee. **Pause Night Owl in Gurugram and Hyderabad**, keep it live in **Bengaluru and Mumbai**, and **immediately restore the ₹25 delivery fee** across all night orders.

**Simulated Impact (not guaranteed savings):** Assuming paused cities' fixed night-shift costs are fully avoidable and control-arm demand represents full-population behavior at ₹25, 8-week night contribution margin flips from **-₹6.32 lakh (observed)** to **+₹0.69 lakh (RCT counterfactual)** — a **+₹7.01 lakh swing** (~₹45.6 lakh annualized delta). Note carefully that inside that total, **Bengaluru carries the profit (+₹75,430)** while **Mumbai sits right at breakeven (-₹6,086)** and benefits most from hub consolidation.

---

## Three Pieces of Evidence

1. **The loss is a fixed-cost density problem, not a broken variable unit model.**
   - Before fixed store costs, night orders are **variable-contribution positive at +₹48.71/order** (`Merchandise Gross Profit` 22% × (GMV − Discounts) + `Delivery Fee Revenue` − `Rider Cost` ₹58 − `Packaging Cost` ₹7).
   - Fixed staffing (`₹2,300/store-night × 896 store-nights = ₹20.61L`, 0 zero-order store-nights) pushes **fully loaded CM** to **-₹21.52/order** (vs. **+₹97.17** day).
   - **Bengaluru** (45.0 ord/store-night, **-₹1.77/ord** observed; **+₹75,430** at ₹25 fee) and **Mumbai** (40.1 ord/store-night, **-₹9.41/ord** observed; **-₹6,086** at ₹25 fee) are near breakeven (~47.2 at current mix; **~37.1 at ₹25 fee**).
   - **Gurugram** (23.4 ord/sn, **-₹50.65/ord** observed; **-₹2,26,502** at ₹25) and **Hyderabad** (22.6 ord/sn, **-₹52.14/ord** observed; **-₹2,10,871** at ₹25) drive **83.8% of total night losses**.

2. **Free delivery burned margin for a novelty lift that vanished by Week 16.**
   - Randomization passed all checks (SRM `p = 0.34`, city balance `p = 0.49`, pre-launch orders `p = 0.83`, `NIGHT15` share 18.0% vs 18.3%).
   - Pooled 8-week night orders/user lift was **+14.85%** (0.7467 vs 0.6501, `p = 1.66e-10`), **but exploratory weekly comparisons collapsed monotonically**: `+36.57%` (W9, Holm `p = 4.5e-16`, BH `q = 4.5e-16`) → `+27.19%` (W10) → `+12.05%` (W11) → `+7.47%` (W15, Holm `p = 0.124`, BH `q = 0.071`) → **`-0.03%` (W16, Holm `p = 0.994`, BH `q = 0.994`)**. Linear decay slope: **-4.26 pp/week** (`R² = 0.81`, `p = 0.0022`).
   - **Statistical vs. business significance:** While pooled lift is highly statistically significant, it is **economically unviable**. Conversion did not significantly move (+0.35 pp, `p = 0.377`), AOV was flat (+₹0.99, user-clustered `p = 0.708`), and **night variable contribution/user fell -₹12.48 (-31.0%, `p = 5.5e-48`)** — total (N+D) variable CM/user fell **-₹7.47 (`p = 0.020`)**.

3. **Growth's daytime "habit / halo" thesis is not supported by the data.**
   - Night repeat rate is high (**85.72%** placed ≥2 night orders), but night ordering did **not** generate statistically significant daytime spillover.
   - Causal RCT test on post-launch day orders/user: **+0.0326 (+0.95%, `p = 0.275`)**; DiD (post − pre): **+0.0392 (`p = 0.125`)**. Observational DiD comparing night users vs. day-only users was slightly negative (**-0.053, `p = 0.089`**).
   - 4-week forecast (Weeks 17–20, *forecast not actuals*) projects **14,002 night orders** — no organic rescue ahead (**-₹3.49L burn** under status quo).

---

## 8-Week P&L Scenarios (Observed vs. Simulated Counterfactuals)

| Scenario | Basis | Est. 8W Orders | 8W Var. CM (₹) | Fixed Store (₹) | 8W Net CM (₹) | CM / Ord | Ann. (₹L) |
|---|---|---:|---:|---:|---:|---:|---:|
| Status Quo (4 cities, 50% free del.) | Observed | 29,343 | 14,29,287 | 20,60,800 | -6,31,513 | -₹21.52 | -41.0 L |
| Charge ₹25 (all 4 cities) | RCT Counterfactual | 27,309 | 16,92,771 | 20,60,800 | -3,68,029 | -₹13.48 | -23.9 L |
| Pause GGN & HYD (keep BLR + MUM) | Simulated | 19,043 | 9,28,163 | 10,30,400 | -1,02,237 | -₹5.37 | -6.6 L |
| **BLR + MUM, Charge ₹25 (Recommended)** | **RCT Counterfactual** | **17,773** | **10,99,744** | **10,30,400** | **+69,344** | **+₹3.90** | **+4.5 L** |
| BLR + MUM, ₹25, No `NIGHT15` | Sensitivity* | 17,773 | 12,50,020 | 10,30,400 | +2,19,620 | +₹12.36 | +14.3 L |
| BLR + MUM, ₹25, 3 stores/city | Sensitivity* | 17,773 | 10,99,744 | 7,72,800 | +3,26,944 | +₹18.40 | +21.3 L |

*\*Assumes paused cities' night-shift fixed costs are fully avoidable, and sensitivity rows assume flat demand (upper bounds; test via holdout before scaling).*

---

## Key Risks & Mitigations

| Risk | Mitigation |
|---|---|
| **Fixed-cost stickiness** when pausing GGN/HYD | Verify labor shift-reallocation & lease terms; partial carry reduces immediate savings vs. simulated table. |
| **Fee-restoration churn** beyond RCT window | Monitor BLR + MUM retention for 4 weeks post-sunset; revisit only if active retention drops >5%. |
| **Higher night refund rate** (2.72% vs 1.81% day) | Audit night picking/inventory quality; refund-adjusted sensitivity (-22% goods margin) trims CM/ord by ₹2.84 (to -₹24.36/ord overall). |
| **Short baseline & competition** (8 post-launch weeks) | Re-test Gurugram/Hyderabad later via 1–2 consolidated hub dark stores rather than permanent exit. |
| **SLA illusion** (80.3% night vs 66.6% day) | Disclose that night promise is **15 min vs 10 min day** when communicating SLA performance. |
