# CFO Memo — Zippto Night Owl

**To:** CFO & VP Growth  
**From:** Analytics  
**Date:** December 2026  
**Scope:** Weeks 9–16 post-launch (Sep 28 – Nov 22, 2026 IST · 173,726 delivered orders · 29,343 night orders · 16 night-enabled stores)

---

## Decision: **Keep & Fix** — Narrow to Bengaluru + Mumbai and End Free Delivery

Do **not** shut down Night Owl everywhere, and do **not** continue waiving the ₹25 night delivery fee. **Pause Night Owl in Gurugram and Hyderabad**, keep it running in **Bengaluru and Mumbai**, and **immediately restore the ₹25 delivery fee** across all night orders.

Under the RCT-calibrated counterfactual, this move flips 8-week night contribution margin from **-₹6.32 lakh to +₹0.69 lakh** (a **+₹7.01 lakh swing**; **~₹45.6 lakh annualized** vs. status-quo burn) while preserving our highest-density metro cohorts.

---

## Three Pieces of Evidence

1. **The loss is a fixed-cost density problem, not a broken unit model.**
   - Before fixed store costs, night orders are **variable-margin positive at +₹48.71/order** (Net Rev ₹113.71 − Rider ₹58.00 − Packaging ₹7.00).
   - Fixed staffing (`₹2,300/store-night × 896 store-nights = ₹20.61L`) pushes loaded night CM to **-₹21.52/order** (vs. **+₹97.17** day).
   - **Bengaluru** (45.0 ord/store-night, **-₹1.77/ord**) and **Mumbai** (40.1 ord/store-night, **-₹9.41/ord**) are already near breakeven (~47 at current mix; **~37.1 at ₹25 fee**).
   - **Gurugram** (23.4 ord/store-night, **-₹50.65/ord**) and **Hyderabad** (22.6 ord/store-night, **-₹52.14/ord**) generate **83.8% of total night losses** (-₹5.29L of -₹6.32L).

2. **Free delivery burned margin for a novelty lift that vanished by Week 16.**
   - Randomization passed all checks (SRM `p = 0.34`, city balance `p = 0.49`, pre-launch orders `p = 0.83`, `NIGHT15` usage 18.0% vs 18.3%).
   - Pooled 8-week night order lift was **+14.85%** (0.7467 vs 0.6501 ord/user, `p = 1.66e-10`), **but weekly lift collapsed monotonically**: `+36.57%` (W9) → `+27.19%` (W10) → `+12.05%` (W11) → `+7.47%` (W15, `p = 0.062`) → **`-0.03%` (W16, `p = 0.994`)**. Linear decay slope: **-4.26 pp/week** (`R² = 0.81`, `p = 0.0022`).
   - Conversion did not significantly move (+0.35 pp, `p = 0.377`) and AOV was flat (+₹0.99, `p = 0.707`).
   - Every free-delivery order surrendered ₹24.73 in pure margin, lowering **night variable CM/user by -₹12.48 (-31.0%, `p = 5.5e-48`)** and **total (N+D) variable CM/user by -₹7.47 (-2.0%, `p = 0.020`)**.

3. **Growth's daytime "habit / halo" thesis is not supported by the data.**
   - Although night repeat rate is strong (**85.72%** placed ≥2 night orders), night orders did **not** generate statistically significant daytime spillover.
   - Causal RCT test on post-launch day orders/user: **+0.0326 (+0.95%, `p = 0.275`)**; DiD (post − pre): **+0.0392 (`p = 0.125`)**. Observational DiD comparing night users vs. day-only users was slightly negative (**-0.053, `p = 0.089`**).
   - 4-week forecast (Weeks 17–20) projects **14,002 night orders** — no organic surge ahead (**-₹3.49L burn** if status quo continues).

---

## 8-Week P&L Scenarios

| Scenario | Est. 8W Orders | 8W Var. CM (₹) | Fixed Store (₹) | 8W Net CM (₹) | CM / Order | Annualized (₹L) |
|---|---:|---:|---:|---:|---:|---:|
| Status Quo (4 cities, 50% free del.) | 29,343 | 14,29,287 | 20,60,800 | -6,31,513 | -₹21.52 | -41.0 L |
| Charge ₹25 (all 4 cities) | 27,309 | 16,92,771 | 20,60,800 | -3,68,029 | -₹13.48 | -23.9 L |
| Pause GGN & HYD (keep BLR + MUM) | 19,043 | 9,28,163 | 10,30,400 | -1,02,237 | -₹5.37 | -6.6 L |
| **BLR + MUM, Charge ₹25 (Recommended)** | **17,773** | **10,99,744** | **10,30,400** | **+69,344** | **+₹3.90** | **+4.5 L** |
| BLR + MUM, ₹25, No `NIGHT15` (upside)* | 17,773 | 12,50,020 | 10,30,400 | +2,19,620 | +₹12.36 | +14.3 L |
| BLR + MUM, ₹25, 3 stores/city (upside)* | 17,773 | 10,99,744 | 7,72,800 | +3,26,944 | +₹18.40 | +21.3 L |

*\*Assumes flat demand (upper-bound sensitivity; test via holdout before scaling).*

---

## Risks & Mitigations

| Risk | Mitigation |
|---|---|
| **Fee-restoration churn** beyond RCT window | Monitor BLR + MUM cohorts for 4 weeks post-sunset; revisit only if active retention drops >5%. |
| **Higher night refund rate** (2.72% vs 1.81% day) | Audit night picking/inventory quality; note deducting 22% goods margin on refunds trims CM/ord by ₹2.84. |
| **Short baseline & competition** (8 post-launch weeks) | Re-test Gurugram/Hyderabad later via 1–2 hub dark stores rather than permanently exiting those cities. |
| **SLA illusion** (80.3% night vs 66.6% day) | Disclose that night promise is **15 min vs 10 min day** when communicating SLA performance internally. |
