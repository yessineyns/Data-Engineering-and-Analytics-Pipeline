-- When do customers place orders? Order count by weekday and hour.
-- Parameters: :start_date, :end_date, :countries (text array, NULL = all)

SELECT
    day_of_week,
    day_name,
    EXTRACT(HOUR FROM invoice_ts)::INT AS hour,
    COUNT(DISTINCT invoice_no)          AS orders,
    SUM(line_total)                     AS gross_revenue
FROM v_sales
WHERE NOT is_cancellation
  AND full_date BETWEEN :start_date AND :end_date
  AND (CAST(:countries AS TEXT[]) IS NULL OR country = ANY (CAST(:countries AS TEXT[])))
GROUP BY day_of_week, day_name, hour
ORDER BY day_of_week, hour;
