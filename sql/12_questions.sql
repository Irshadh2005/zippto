-- Zippto Night Owl: SQL Queries for the 12 Business Questions
-- Executed against data/processed/zippto.db
-- Definitions:
--   Night = orders placed 00:00 to 03:59:59 IST (hour < 4). Everything else = day.
--   Since launch = orders placed on or after 2026-09-28 00:00:00 IST (is_post_launch = 1).
--   Cleaned = duplicates removed (by order_id after city & IST normalization),
--             test orders removed (is_test = 0), canonical city names, IST timestamps,
--             delivered orders only. Refunds linked by base order_id (stripping '-R').

-- Q01: How many delivered orders are there after cleaning (all 16 weeks)?
SELECT
    COUNT(*) AS delivered_orders_all_16_weeks
FROM orders_clean
WHERE status = 'DELIVERED';

-- Q02: Net GMV (GMV minus refunds) by city since launch, ranked.
WITH refunds_by_order AS (
    SELECT
        SUBSTR(order_id, 1, LENGTH(order_id) - 2) AS base_order_id,
        SUM(ABS(gmv)) AS refund_gmv
    FROM orders_clean
    WHERE status = 'REFUNDED'
    GROUP BY 1
)
SELECT
    RANK() OVER (ORDER BY SUM(d.gmv - COALESCE(r.refund_gmv, 0.0)) DESC) AS city_rank,
    d.city,
    COUNT(*) AS delivered_orders,
    ROUND(SUM(d.gmv), 2) AS gross_gmv_inr,
    ROUND(SUM(COALESCE(r.refund_gmv, 0.0)), 2) AS refunded_gmv_inr,
    ROUND(SUM(d.gmv - COALESCE(r.refund_gmv, 0.0)), 2) AS net_gmv_inr
FROM orders_clean d
LEFT JOIN refunds_by_order r ON d.order_id = r.base_order_id
WHERE d.status = 'DELIVERED'
  AND d.is_post_launch = 1
GROUP BY d.city
ORDER BY net_gmv_inr DESC;

-- Q03: What share of orders since launch are night orders (%)?
SELECT
    COUNT(*) AS total_orders_since_launch,
    SUM(CASE WHEN is_night = 1 THEN 1 ELSE 0 END) AS night_orders,
    SUM(CASE WHEN is_night = 0 THEN 1 ELSE 0 END) AS day_orders,
    ROUND(100.0 * SUM(CASE WHEN is_night = 1 THEN 1 ELSE 0 END) / COUNT(*), 4) AS night_order_share_pct
FROM orders_clean
WHERE status = 'DELIVERED'
  AND is_post_launch = 1;

-- Q04: Average order value (GMV) of night and of day orders since launch.
SELECT
    CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS daypart,
    COUNT(*) AS delivered_orders,
    ROUND(SUM(gmv), 2) AS total_gmv_inr,
    ROUND(AVG(gmv), 2) AS aov_gmv_inr
FROM orders_clean
WHERE status = 'DELIVERED'
  AND is_post_launch = 1
GROUP BY is_night
ORDER BY is_night DESC;

-- Q05: On-time % (delivered_minutes <= promised_minutes) for night and day since launch.
SELECT
    CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS daypart,
    COUNT(*) AS delivered_orders,
    SUM(CASE WHEN delivered_minutes <= promised_minutes THEN 1 ELSE 0 END) AS on_time_orders,
    ROUND(100.0 * SUM(CASE WHEN delivered_minutes <= promised_minutes THEN 1 ELSE 0 END) / COUNT(*), 2) AS on_time_pct
FROM orders_clean
WHERE status = 'DELIVERED'
  AND is_post_launch = 1
GROUP BY is_night
ORDER BY is_night DESC;

-- Q06: Contribution margin per order for night and day since launch
--      (net revenue = 22%*(GMV - discount) + delivery_fee, minus rider, packaging=7,
--       and night store cost = 2300/store-night including zero-order store-nights).
WITH order_econ AS (
    SELECT
        d.is_night,
        COUNT(*) AS orders,
        SUM(0.22 * (d.gmv - d.discount) + d.delivery_fee) AS net_revenue,
        SUM(rc.rider_cost_per_order) AS rider_cost,
        SUM(7.0) AS packaging_cost
    FROM orders_clean d
    JOIN cost_rider_by_hour rc ON d.hour = rc.hour
    WHERE d.status = 'DELIVERED'
      AND d.is_post_launch = 1
    GROUP BY d.is_night
),
night_fixed AS (
    SELECT SUM(night_store_cost) AS total_night_store_cost
    FROM store_nights
)
SELECT
    CASE WHEN e.is_night = 1 THEN 'Night' ELSE 'Day' END AS daypart,
    e.orders,
    ROUND(e.net_revenue / e.orders, 2) AS net_revenue_per_order,
    ROUND(e.rider_cost / e.orders, 2) AS rider_cost_per_order,
    ROUND(e.packaging_cost / e.orders, 2) AS packaging_cost_per_order,
    ROUND(CASE WHEN e.is_night = 1 THEN nf.total_night_store_cost / e.orders ELSE 0.0 END, 2) AS night_store_cost_per_order,
    ROUND(
        (e.net_revenue - e.rider_cost - e.packaging_cost
         - CASE WHEN e.is_night = 1 THEN nf.total_night_store_cost ELSE 0.0 END) / e.orders,
        2
    ) AS contribution_margin_per_order_inr
FROM order_econ e
CROSS JOIN night_fixed nf
ORDER BY e.is_night DESC;

-- Q07: Which city has the most negative contribution margin per night order?
WITH city_night_orders AS (
    SELECT
        d.city,
        COUNT(*) AS night_orders,
        SUM(0.22 * (d.gmv - d.discount) + d.delivery_fee) AS net_revenue,
        SUM(rc.rider_cost_per_order) AS rider_cost,
        SUM(7.0) AS packaging_cost
    FROM orders_clean d
    JOIN cost_rider_by_hour rc ON d.hour = rc.hour
    WHERE d.status = 'DELIVERED'
      AND d.is_post_launch = 1
      AND d.is_night = 1
    GROUP BY d.city
),
city_store_cost AS (
    SELECT
        city,
        COUNT(*) AS store_nights,
        SUM(night_store_cost) AS total_store_cost
    FROM store_nights
    GROUP BY city
)
SELECT
    c.city,
    c.night_orders,
    s.store_nights,
    ROUND(c.net_revenue / c.night_orders, 2) AS net_rev_per_order,
    ROUND((c.rider_cost + c.packaging_cost) / c.night_orders, 2) AS var_cost_per_order,
    ROUND(s.total_store_cost / c.night_orders, 2) AS store_cost_per_order,
    ROUND((c.net_revenue - c.rider_cost - c.packaging_cost - s.total_store_cost) / c.night_orders, 2) AS cm_per_night_order_inr,
    ROUND(c.net_revenue - c.rider_cost - c.packaging_cost - s.total_store_cost, 2) AS total_cm_inr
FROM city_night_orders c
JOIN city_store_cost s ON c.city = s.city
ORDER BY cm_per_night_order_inr ASC;

-- Q08: Night repeat rate: of customers with >=1 night order since launch, what % placed 2+?
WITH customer_night_orders AS (
    SELECT
        customer_id,
        COUNT(*) AS n_night_orders
    FROM orders_clean
    WHERE status = 'DELIVERED'
      AND is_post_launch = 1
      AND is_night = 1
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS night_customers,
    SUM(CASE WHEN n_night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_night_customers,
    ROUND(100.0 * SUM(CASE WHEN n_night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_repeat_rate_pct
FROM customer_night_orders;

-- Q09: Refund rate (refunded GMV as % of GMV) for night and day orders since launch.
--      Refunds are joined to their base order_id so the 6-hour refund lag does not misclassify day/night.
WITH refunds_by_order AS (
    SELECT
        SUBSTR(order_id, 1, LENGTH(order_id) - 2) AS base_order_id,
        SUM(ABS(gmv)) AS refund_gmv
    FROM orders_clean
    WHERE status = 'REFUNDED'
    GROUP BY 1
)
SELECT
    CASE WHEN d.is_night = 1 THEN 'Night' ELSE 'Day' END AS daypart,
    COUNT(*) AS delivered_orders,
    ROUND(SUM(d.gmv), 2) AS gross_gmv_inr,
    ROUND(SUM(COALESCE(r.refund_gmv, 0.0)), 2) AS refunded_gmv_inr,
    ROUND(100.0 * SUM(COALESCE(r.refund_gmv, 0.0)) / SUM(d.gmv), 2) AS refund_rate_pct
FROM orders_clean d
LEFT JOIN refunds_by_order r ON d.order_id = r.base_order_id
WHERE d.status = 'DELIVERED'
  AND d.is_post_launch = 1
GROUP BY d.is_night
ORDER BY d.is_night DESC;

-- Q10: How many duplicate order rows did you remove?
SELECT
    COUNT(*) AS raw_rows,
    COUNT(DISTINCT order_id) AS unique_order_ids,
    COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_order_rows_removed
FROM orders_raw;

-- Q11: How many raw rows have timestamps stamped in UTC?
SELECT
    COUNT(*) AS raw_utc_rows
FROM orders_raw
WHERE source_system = 'legacy_pos'
   OR created_at LIKE '%Z';

-- Q12: Experiment: night orders per assigned user in free_delivery vs control since launch, and % lift.
WITH assigned AS (
    SELECT
        experiment_group,
        COUNT(*) AS assigned_users
    FROM experiment_assignment
    GROUP BY experiment_group
),
night_orders_by_group AS (
    SELECT
        e.experiment_group,
        COUNT(d.order_id) AS night_orders
    FROM experiment_assignment e
    LEFT JOIN orders_clean d
      ON e.customer_id = d.customer_id
     AND d.status = 'DELIVERED'
     AND d.is_post_launch = 1
     AND d.is_night = 1
    GROUP BY e.experiment_group
),
metrics AS (
    SELECT
        a.experiment_group,
        a.assigned_users,
        n.night_orders,
        1.0 * n.night_orders / a.assigned_users AS orders_per_user
    FROM assigned a
    JOIN night_orders_by_group n ON a.experiment_group = n.experiment_group
)
SELECT
    m.experiment_group,
    m.assigned_users,
    m.night_orders,
    ROUND(m.orders_per_user, 4) AS night_orders_per_assigned_user,
    ROUND(
        100.0 * (
            (SELECT orders_per_user FROM metrics WHERE experiment_group = 'free_delivery')
            - (SELECT orders_per_user FROM metrics WHERE experiment_group = 'control')
        ) / (SELECT orders_per_user FROM metrics WHERE experiment_group = 'control'),
        2
    ) AS pct_lift_fd_vs_control
FROM metrics m
ORDER BY m.experiment_group DESC;
