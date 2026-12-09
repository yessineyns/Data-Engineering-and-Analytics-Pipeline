"""Load step: write the star schema tables into PostgreSQL.

Two important ideas:

* One transaction. Creating the tables and loading every row happens
  inside a single transaction (`engine.begin()`). If anything fails half
  way, PostgreSQL rolls everything back, so the dashboard never sees a
  half-loaded warehouse. Running the pipeline twice gives the same result
  (the load is "idempotent").

* Bulk loading with COPY. Inserting a million rows one INSERT at a time
  is slow. PostgreSQL's COPY command streams a CSV straight into a table
  and is typically 10-50x faster than row-by-row inserts.
"""

import io
import logging
from pathlib import Path

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from pipeline import config

logger = logging.getLogger(__name__)

# Dimensions before facts: the fact table's foreign keys must point at existing rows.
LOAD_ORDER = ["dim_date", "dim_customer", "dim_product", "dim_country", "fact_sales"]


def run_sql_file(conn: Connection, path: Path) -> None:
    """Execute a .sql file that may contain several statements."""
    sql = path.read_text()
    # exec_driver_sql passes the text straight to psycopg, which accepts
    # multiple statements separated by semicolons.
    conn.exec_driver_sql(sql)


def copy_dataframe(conn: Connection, df: pd.DataFrame, table: str) -> int:
    """Bulk-load a DataFrame into `table` with PostgreSQL COPY. Returns the row count."""
    buffer = io.StringIO()
    df.to_csv(buffer, index=False, header=False)
    buffer.seek(0)

    columns = ", ".join(df.columns)
    raw_conn = conn.connection.driver_connection  # the underlying psycopg connection
    with raw_conn.cursor() as cur:
        with cur.copy(f"COPY {table} ({columns}) FROM STDIN WITH (FORMAT csv)") as copy:
            while chunk := buffer.read(1024 * 1024):
                copy.write(chunk)
    return len(df)


def load(tables: dict[str, pd.DataFrame], engine: Engine) -> dict[str, int]:
    """Re-create the schema and load every table in one transaction."""
    missing = [name for name in LOAD_ORDER if name not in tables]
    if missing:
        raise ValueError(f"Missing table(s) to load: {', '.join(missing)}")

    counts = {}
    with engine.begin() as conn:
        run_sql_file(conn, config.SQL_DIR / "schema.sql")
        for name in LOAD_ORDER:
            counts[name] = copy_dataframe(conn, tables[name], name)
            logger.info("Loaded %-13s %10s rows", name, f"{counts[name]:,}")
        run_sql_file(conn, config.SQL_DIR / "indexes.sql")
        # Refresh planner statistics so queries use the new indexes well.
        conn.execute(text("ANALYZE"))
    return counts
