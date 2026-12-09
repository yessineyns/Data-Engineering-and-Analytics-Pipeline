-- Monthly cohort retention.
--
-- A cohort is the group of customers whose first purchase fell in the same
-- month. For each cohort we count how many customers bought again 1, 2, 3...
-- months later, as a percentage of the cohort's size.
--
-- The date filter is NOT applied here on purpose: retention needs each
-- cohort's full history. Only :countries is used.

WITH activity AS (
    SELECT DISTINCT
        customer_id,
        DATE_TRUNC('month', first_purchase_date)::DATE AS cohort_month,
        DATE_TRUNC('month', full_date)::DATE           AS activity_month
    FROM v_sales
    WHERE NOT is_cancellation
      AND customer_id <> 'UNKNOWN'
      AND first_purchase_date IS NOT NULL
      AND (CAST(:countries AS TEXT[]) IS NULL OR country = ANY (CAST(:countries AS TEXT[])))
),
cohort_activity AS (
    SELECT
        cohort_month,
        (EXTRACT(YEAR FROM AGE(activity_month, cohort_month)) * 12
         + EXTRACT(MONTH FROM AGE(activity_month, cohort_month)))::INT AS months_since_first,
        COUNT(DISTINCT customer_id)                                     AS active_customers
    FROM activity
    GROUP BY 1, 2
),
cohort_size AS (
    SELECT cohort_month, active_customers AS cohort_customers
    FROM cohort_activity
    WHERE months_since_first = 0
)
SELECT
    ca.cohort_month,
    ca.months_since_first,
    cs.cohort_customers,
    ca.active_customers,
    ROUND(100.0 * ca.active_customers / cs.cohort_customers, 1) AS retention_pct
FROM cohort_activity ca
JOIN cohort_size cs USING (cohort_month)
ORDER BY ca.cohort_month, ca.months_since_first;
