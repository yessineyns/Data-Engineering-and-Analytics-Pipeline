"""Pipeline entry point.

Usage:
    python -m pipeline.run                  # full run (uses cached download if present)
    python -m pipeline.run --force-download # re-download the dataset first

Each run is recorded in the etl_run_log table (start, end, status, row
counts, error message) so failures are visible, not just printed and lost.
"""

import argparse
import json
import logging
import sys
import time
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.engine import Engine

from pipeline import config
from pipeline.clean import clean, save_rejected
from pipeline.db import check_connection, get_engine
from pipeline.extract import extract
from pipeline.load import load, run_sql_file
from pipeline.transform import transform
from pipeline.validate import (
    log_report,
    quality_report,
    validate_clean,
    validate_schema,
    write_reports,
)

logger = logging.getLogger("pipeline")


def start_run(engine: Engine) -> int:
    """Create the run log table if needed and insert a 'running' row."""
    with engine.begin() as conn:
        run_sql_file(conn, config.SQL_DIR / "etl_run_log.sql")
        return conn.execute(
            text(
                "INSERT INTO etl_run_log (started_at, status) "
                "VALUES (:started, 'running') RETURNING run_id"
            ),
            {"started": datetime.now()},
        ).scalar_one()


def finish_run(engine: Engine, run_id: int, status: str, **fields) -> None:
    """Update the run log row. Runs in its own transaction so failures are recorded too."""
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                UPDATE etl_run_log
                SET finished_at = :finished,
                    status = :status,
                    rows_extracted = :rows_extracted,
                    rows_loaded = :rows_loaded,
                    rows_rejected = :rows_rejected,
                    rejected_by_reason = CAST(:rejected_by_reason AS JSONB),
                    error_message = :error_message
                WHERE run_id = :run_id
                """
            ),
            {
                "finished": datetime.now(),
                "status": status,
                "run_id": run_id,
                "rows_extracted": fields.get("rows_extracted"),
                "rows_loaded": fields.get("rows_loaded"),
                "rows_rejected": fields.get("rows_rejected"),
                "rejected_by_reason": json.dumps(fields.get("rejected_by_reason") or {}),
                "error_message": fields.get("error_message"),
            },
        )


def run_pipeline(engine: Engine, force_download: bool = False) -> dict[str, int]:
    """Run extract -> validate -> clean -> validate -> transform -> load."""
    stats: dict = {}
    run_id = start_run(engine)
    logger.info("Started pipeline run %d", run_id)
    t0 = time.perf_counter()
    try:
        raw = extract(force=force_download)
        stats["rows_extracted"] = len(raw)

        validate_schema(raw)
        before = quality_report(raw, stage="raw")
        log_report(before)

        result = clean(raw)
        validate_clean(result.clean)
        after = quality_report(result.clean, stage="clean")
        log_report(after)
        write_reports([before, after], config.PROCESSED_DIR / "quality_report.json")
        save_rejected(result.rejected, config.REJECTED_DIR / "rejected_rows.csv")
        stats["rows_rejected"] = len(result.rejected)
        stats["rejected_by_reason"] = (
            result.rejected["reject_reason"].value_counts().astype(int).to_dict()
        )

        tables = transform(result.clean)
        counts = load(tables, engine)
        stats["rows_loaded"] = counts["fact_sales"]
    except Exception as exc:
        finish_run(engine, run_id, "failed", error_message=str(exc)[:2000], **stats)
        logger.exception("Pipeline run %d failed", run_id)
        raise

    finish_run(engine, run_id, "success", **stats)
    logger.info("Pipeline run %d succeeded in %.1fs", run_id, time.perf_counter() - t0)
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the retail sales ETL pipeline.")
    parser.add_argument(
        "--force-download", action="store_true", help="re-download and re-read the raw dataset"
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    engine = get_engine()
    try:
        check_connection(engine)
        run_pipeline(engine, force_download=args.force_download)
    except Exception as exc:  # show a short message instead of a long traceback
        logger.error("Pipeline failed: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
