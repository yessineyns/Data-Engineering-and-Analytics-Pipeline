-- Net revenue and customers per country, with each country's share of the total.
--
-- SUM(...) OVER () without PARTITION BY is the grand total over all rows,
-- which turns each country's revenue into a percentage in one query.
-- Parameters: :start_date, :end_date, :countries (text array, NULL = all)

WITH by_country AS (
    SELECT
        country,
        SUM(line_total)                                                 AS net_revenue,
        COUNT(DISTINCT invoice_no) FILTER (WHERE NOT is_cancellation)   AS orders,
        COUNT(DISTINCT customer_id)
            FILTER (WHERE NOT is_cancellation AND customer_id <> 'UNKNOWN') AS customers
    FROM v_sales
    WHERE full_date BETWEEN :start_date AND :end_date
      AND (CAST(:countries AS TEXT[]) IS NULL OR country = ANY (CAST(:countries AS TEXT[])))
    GROUP BY country
)
SELECT
    country,
    net_revenue,
    orders,
    customers,
    ROUND(100.0 * net_revenue / NULLIF(SUM(net_revenue) OVER (), 0), 2) AS revenue_share_pct
FROM by_country
ORDER BY net_revenue DESC;
