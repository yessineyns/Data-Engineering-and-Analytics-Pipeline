"""Extract step: download the raw dataset and read it into a DataFrame.

The UCI download is a zip archive holding one Excel file with two sheets
(2009-2010 and 2010-2011). Some mirrors ship the same data as a single CSV
inside the zip, so both layouts are supported.

Everything is read as text (dtype=str). Type conversion happens later, in
the validate/clean steps, where bad values can be counted and reported
instead of crashing the read.
"""

import io
import logging
import zipfile
from pathlib import Path

import pandas as pd
import requests

from pipeline import config

logger = logging.getLogger(__name__)

RAW_COLUMNS = [
    "Invoice",
    "StockCode",
    "Description",
    "Quantity",
    "InvoiceDate",
    "Price",
    "Customer ID",
    "Country",
]


class ExtractError(RuntimeError):
    """Raised when the raw dataset cannot be downloaded or read."""


def download_dataset(url: str, destination: Path, force: bool = False, timeout: int = 60) -> Path:
    """Download the dataset archive to `destination`.

    Skips the download if the file already exists (unless force=True), so
    re-running the pipeline does not hit the network every time.
    The file is written to a temporary name first and renamed at the end,
    so an interrupted download never leaves a half-written file behind.
    """
    if destination.exists() and not force:
        logger.info("Using cached archive %s", destination)
        return destination

    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = destination.with_suffix(destination.suffix + ".part")
    logger.info("Downloading dataset from %s", url)
    try:
        with requests.get(url, stream=True, timeout=timeout) as response:
            response.raise_for_status()
            with open(tmp_path, "wb") as f:
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    f.write(chunk)
    except requests.RequestException as exc:
        tmp_path.unlink(missing_ok=True)
        raise ExtractError(f"Failed to download dataset from {url}: {exc}") from exc

    tmp_path.replace(destination)
    logger.info("Saved archive to %s (%.1f MB)", destination, destination.stat().st_size / 1e6)
    return destination


def _read_excel_sheets(data: bytes) -> pd.DataFrame:
    """Read every sheet of an Excel workbook and stack them into one DataFrame."""
    sheets = pd.read_excel(io.BytesIO(data), sheet_name=None, dtype=str, engine="openpyxl")
    logger.info("Read %d sheet(s): %s", len(sheets), ", ".join(sheets))
    return pd.concat(sheets.values(), ignore_index=True)


def read_archive(archive_path: Path) -> pd.DataFrame:
    """Read the raw data from a zip archive (containing .xlsx or .csv) or a plain .csv."""
    if not archive_path.exists():
        raise ExtractError(f"Archive not found: {archive_path}")

    if not zipfile.is_zipfile(archive_path):
        if archive_path.suffix.lower() == ".csv":
            return pd.read_csv(archive_path, dtype=str, keep_default_na=False, na_values=[""])
        raise ExtractError(f"{archive_path} is neither a zip archive nor a CSV file")

    with zipfile.ZipFile(archive_path) as zf:
        members = [m for m in zf.namelist() if not m.startswith("__MACOSX")]
        excel = [m for m in members if m.lower().endswith((".xlsx", ".xls"))]
        csvs = [m for m in members if m.lower().endswith(".csv")]

        if excel:
            logger.info("Reading Excel file %s (this can take a few minutes)", excel[0])
            return _read_excel_sheets(zf.read(excel[0]))
        if csvs:
            logger.info("Reading CSV file %s", csvs[0])
            with zf.open(csvs[0]) as f:
                return pd.read_csv(f, dtype=str, keep_default_na=False, na_values=[""])

    raise ExtractError(f"No .xlsx or .csv file found inside {archive_path}")


def extract(
    url: str = config.DATASET_URL,
    archive_path: Path = config.RAW_ARCHIVE_PATH,
    raw_csv_path: Path = config.RAW_CSV_PATH,
    force: bool = False,
) -> pd.DataFrame:
    """Run the whole extract step and return the raw DataFrame.

    Reading the Excel file is slow (about 1M rows), so the first run also
    saves a raw CSV copy; later runs read that copy, which takes seconds.
    """
    if raw_csv_path.exists() and not force:
        logger.info("Reading cached raw CSV %s", raw_csv_path)
        df = pd.read_csv(raw_csv_path, dtype=str, keep_default_na=False, na_values=[""])
    else:
        download_dataset(url, archive_path, force=force)
        df = read_archive(archive_path)
        raw_csv_path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(raw_csv_path, index=False)
        logger.info("Saved raw CSV copy to %s", raw_csv_path)

    logger.info("Extracted %s rows and %d columns", f"{len(df):,}", df.shape[1])
    return df
