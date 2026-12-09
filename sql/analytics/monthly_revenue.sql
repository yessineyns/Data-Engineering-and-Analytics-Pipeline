-- Revenue trend by month with month-over-month growth.
--
-- LAG() is a window function: it reads the previous row's value (here,
-- last month's revenue) without a self-join.
-- Parameters: :start_date, :end_date, :countries (text array, NULL = all)

WITH monthly AS (
    SELECT
        DATE_TRUNC('month', full_date)::DATE                            AS month,
        SUM(line_total) FILTER (WHERE NOT is_cancellation)              AS gross_revenue,
        SUM(line_total)                                                 AS net_revenue,
        COUNT(DISTINCT invoice_no) FILTER (WHERE NOT is_cancellation)   AS orders,
        COUNT(DISTINCT customer_id)
            FILTER (WHERE NOT is_cancellation AND customer_id <> 'UNKNOWN') AS customers,
        COUNT(DISTINCT invoice_no) FILTER (WHERE is_cancellation)       AS cancelled_orders,
        COUNT(DISTINCT invoice_no)                                      AS all_invoices
    FROM v_sales
    WHERE full_date BETWEEN :start_date AND :end_date
      AND (CAST(:countries AS TEXT[]) IS NULL OR country = ANY (CAST(:countries AS TEXT[])))
    GROUP BY 1
)
SELECT
    month,
    gross_revenue,
    net_revenue,
    orders,
    customers,
    ROUND(gross_revenue / NULLIF(orders, 0), 2)                         AS avg_order_value,
    ROUND(100.0 * cancelled_orders / NULLIF(all_invoices, 0), 2)        AS cancellation_rate_pct,
    ROUND(
        100.0 * (net_revenue - LAG(net_revenue) OVER (ORDER BY month))
        / NULLIF(LAG(net_revenue) OVER (ORDER BY month), 0),
        2
    )                                                                   AS mom_growth_pct
FROM monthly
ORDER BY month;
