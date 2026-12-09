-- Run after fact_sales is loaded (see load.py).
-- Every dashboard filter joins or filters on these columns.
CREATE INDEX idx_fact_sales_date     ON fact_sales (date_key);
CREATE INDEX idx_fact_sales_customer ON fact_sales (customer_key);
CREATE INDEX idx_fact_sales_product  ON fact_sales (product_key);
CREATE INDEX idx_fact_sales_country  ON fact_sales (country_key);
CREATE INDEX idx_fact_sales_invoice  ON fact_sales (invoice_no);
