"""Central configuration.

Every setting comes from environment variables (optionally loaded from a
.env file) so that credentials never live in the code, and the same code
runs on a laptop, in CI, or on a server.
"""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
REJECTED_DIR = DATA_DIR / "rejected"
SQL_DIR = PROJECT_ROOT / "sql"
ANALYTICS_SQL_DIR = SQL_DIR / "analytics"

DEFAULT_DATASET_URL = "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"
DATASET_URL = os.getenv("DATASET_URL", DEFAULT_DATASET_URL)
RAW_ARCHIVE_PATH = RAW_DIR / "online_retail_II.zip"
RAW_CSV_PATH = RAW_DIR / "online_retail_II_raw.csv"


@dataclass(frozen=True)
class DatabaseSettings:
    host: str
    port: int
    name: str
    user: str
    password: str

    @property
    def url(self) -> str:
        """SQLAlchemy connection URL using the psycopg (v3) driver."""
        return (
            f"postgresql+psycopg://{self.user}:{self.password}@{self.host}:{self.port}/{self.name}"
        )


def get_db_settings(test: bool = False) -> DatabaseSettings:
    """Read database settings from the environment.

    Args:
        test: if True, use TEST_DB_NAME so tests never touch the real database.
    """
    if test:
        name = os.getenv("TEST_DB_NAME", "retail_dw_test")
    else:
        name = os.getenv("DB_NAME", "retail_dw")
    return DatabaseSettings(
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "5432")),
        name=name,
        user=os.getenv("DB_USER", "retail"),
        password=os.getenv("DB_PASSWORD", "retail"),
    )
