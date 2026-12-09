-- Best-selling products by net revenue.
--
-- RANK() numbers the products from 1 (highest revenue); ties share a rank.
-- Parameters: :start_date, :end_date, :countries, :limit

WITH product_sales AS (
    SELECT
        stock_code,
        description,
        SUM(line_total)                                           AS net_revenue,
        SUM(quantity)                                             AS net_units,
        COUNT(DISTINCT invoice_no) FILTER (WHERE NOT is_cancellation) AS orders
    FROM v_sales
    WHERE full_date BETWEEN :start_date AND :end_date
      AND (CAST(:countries AS TEXT[]) IS NULL OR country = ANY (CAST(:countries AS TEXT[])))
    GROUP BY stock_code, description
)
SELECT
    RANK() OVER (ORDER BY net_revenue DESC) AS revenue_rank,
    stock_code,
    description,
    net_revenue,
    net_units,
    orders
FROM product_sales
ORDER BY net_revenue DESC, stock_code
LIMIT :limit;
