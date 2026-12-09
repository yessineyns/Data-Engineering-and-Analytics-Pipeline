-- Pipeline run history. Created once and kept across reloads,
-- so it is separate from schema.sql (which drops and re-creates tables).

CREATE TABLE IF NOT EXISTS etl_run_log (
    run_id              SERIAL PRIMARY KEY,
    started_at          TIMESTAMP   NOT NULL,
    finished_at         TIMESTAMP,
    status              VARCHAR(10) NOT NULL CHECK (status IN ('running', 'success', 'failed')),
    rows_extracted      INT,
    rows_loaded         INT,
    rows_rejected       INT,
    rejected_by_reason  JSONB,
    error_message       TEXT
);
