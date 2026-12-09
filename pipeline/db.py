"""Database helpers shared by the pipeline and the dashboard."""

import logging

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError

from pipeline.config import get_db_settings

logger = logging.getLogger(__name__)


class DatabaseConnectionError(RuntimeError):
    """Raised when PostgreSQL cannot be reached."""


def get_engine(test: bool = False) -> Engine:
    """Create a SQLAlchemy engine.

    The engine manages a pool of connections; create one per process and reuse it.
    """
    settings = get_db_settings(test=test)
    return create_engine(settings.url, pool_pre_ping=True)


def check_connection(engine: Engine) -> str:
    """Run a trivial query to prove the database is reachable.

    Returns the PostgreSQL version string, or raises DatabaseConnectionError
    with a helpful hint instead of a long driver traceback.
    """
    try:
        with engine.connect() as conn:
            return conn.execute(text("SELECT version()")).scalar_one()
    except OperationalError as exc:
        raise DatabaseConnectionError(
            "Could not connect to PostgreSQL. Is the database running? "
            "Try `docker compose up -d` and check your .env settings."
        ) from exc


if __name__ == "__main__":
    # Smoke test: python -m pipeline.db
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    version = check_connection(get_engine())
    logger.info("Connected: %s", version)
