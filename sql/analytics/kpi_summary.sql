-- Headline KPIs for the selected period and countries.
--
-- Definitions
--   gross_revenue   : value of all non-cancelled invoice lines
--   cancelled_value : value of cancelled lines (shown as a positive number)
--   net_revenue     : gross_revenue - cancelled_value
--   orders          : distinct non-cancelled invoices
--   customers       : distinct known customers who bought something
--   avg_order_value : gross_revenue / orders
--   cancellation_rate_pct : cancelled invoices / all invoices
--
-- Parameters: :start_date, :end_date, :countries (text array, NULL = all)
-- FILTER (WHERE ...) is conditional aggregation: one pass over the data
-- computes several differently-filtered totals.

SELECT
    COALESCE(SUM(line_total) FILTER (WHERE NOT is_cancellation), 0)   AS gross_revenue,
    COALESCE(-SUM(line_total) FILTER (WHERE is_cancellation), 0)      AS cancelled_value,
    COALESCE(SUM(line_total), 0)                                      AS net_revenue,
    COUNT(DISTINCT invoice_no) FILTER (WHERE NOT is_cancellation)     AS orders,
    COUNT(DISTINCT customer_id)
        FILTER (WHERE NOT is_cancellation AND customer_id <> 'UNKNOWN') AS customers,
    COALESCE(SUM(quantity) FILTER (WHERE NOT is_cancellation), 0)     AS units_sold,
    ROUND(
        SUM(line_total) FILTER (WHERE NOT is_cancellation)
        / NULLIF(COUNT(DISTINCT invoice_no) FILTER (WHERE NOT is_cancellation), 0),
        2
    )                                                                 AS avg_order_value,
    ROUND(
        100.0 * COUNT(DISTINCT invoice_no) FILTER (WHERE is_cancellation)
        / NULLIF(COUNT(DISTINCT invoice_no), 0),
        2
    )                                                                 AS cancellation_rate_pct
FROM v_sales
WHERE full_date BETWEEN :start_date AND :end_date
  AND (CAST(:countries AS TEXT[]) IS NULL OR country = ANY (CAST(:countries AS TEXT[])));
