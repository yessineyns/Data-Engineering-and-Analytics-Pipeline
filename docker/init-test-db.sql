-- Runs once, when the Postgres container is created for the first time.
-- A separate database keeps integration tests from touching real data.
CREATE DATABASE retail_dw_test;
