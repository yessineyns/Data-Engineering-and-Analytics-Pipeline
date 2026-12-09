import zipfile

import pandas as pd
import pytest
import requests

from pipeline import extract as extract_module
from pipeline.extract import ExtractError, download_dataset, extract, read_archive

SAMPLE = pd.DataFrame(
    {
        "Invoice": ["489434", "C489449"],
        "StockCode": ["85048", "22087"],
        "Description": ["GLASS BALL", "PAPER BUNTING"],
        "Quantity": ["12", "-12"],
        "InvoiceDate": ["2009-12-01 07:45:00", "2009-12-01 10:33:00"],
        "Price": ["6.95", "2.95"],
        "Customer ID": ["13085", None],
        "Country": ["United Kingdom", "Australia"],
    }
)


def _zip_with(tmp_path, name, writer):
    inner = tmp_path / name
    writer(inner)
    archive = tmp_path / "archive.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.write(inner, arcname=name)
    return archive


def test_read_archive_with_csv_inside(tmp_path):
    archive = _zip_with(tmp_path, "data.csv", lambda p: SAMPLE.to_csv(p, index=False))

    df = read_archive(archive)

    assert list(df.columns) == list(SAMPLE.columns)
    assert len(df) == 2
    # Everything is read as text, and empty cells become missing values.
    assert df.loc[0, "Quantity"] == "12"
    assert pd.isna(df.loc[1, "Customer ID"])


def test_read_archive_stacks_all_excel_sheets(tmp_path):
    def write_two_sheets(path):
        with pd.ExcelWriter(path) as writer:
            SAMPLE.iloc[:1].to_excel(writer, sheet_name="Year 2009-2010", index=False)
            SAMPLE.iloc[1:].to_excel(writer, sheet_name="Year 2010-2011", index=False)

    archive = _zip_with(tmp_path, "online_retail_II.xlsx", write_two_sheets)

    df = read_archive(archive)

    assert len(df) == 2
    assert set(df["Invoice"]) == {"489434", "C489449"}


def test_read_archive_rejects_unknown_file(tmp_path):
    bogus = tmp_path / "data.bin"
    bogus.write_bytes(b"not data")

    with pytest.raises(ExtractError):
        read_archive(bogus)


def test_read_archive_missing_file(tmp_path):
    with pytest.raises(ExtractError, match="not found"):
        read_archive(tmp_path / "missing.zip")


def test_download_skips_when_file_is_cached(tmp_path, monkeypatch):
    cached = tmp_path / "archive.zip"
    cached.write_bytes(b"already here")

    def fail_if_called(*args, **kwargs):
        raise AssertionError("network should not be used")

    monkeypatch.setattr(extract_module.requests, "get", fail_if_called)

    assert download_dataset("http://example.com/x.zip", cached) == cached


class _FakeResponse:
    def __init__(self, status=200, body=b"zipbytes"):
        self.status = status
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        if self.status >= 400:
            raise requests.HTTPError(f"{self.status} error")

    def iter_content(self, chunk_size):
        yield self.body


def test_download_writes_file(tmp_path, monkeypatch):
    monkeypatch.setattr(extract_module.requests, "get", lambda *a, **k: _FakeResponse())
    dest = tmp_path / "raw" / "archive.zip"

    download_dataset("http://example.com/x.zip", dest)

    assert dest.read_bytes() == b"zipbytes"
    assert not dest.with_suffix(".zip.part").exists()


def test_download_failure_raises_extract_error(tmp_path, monkeypatch):
    monkeypatch.setattr(extract_module.requests, "get", lambda *a, **k: _FakeResponse(404))
    dest = tmp_path / "archive.zip"

    with pytest.raises(ExtractError, match="Failed to download"):
        download_dataset("http://example.com/x.zip", dest)
    assert not dest.exists()


def test_extract_saves_and_reuses_raw_csv(tmp_path):
    archive = _zip_with(tmp_path, "data.csv", lambda p: SAMPLE.to_csv(p, index=False))
    raw_csv = tmp_path / "raw.csv"

    first = extract(url="unused", archive_path=archive, raw_csv_path=raw_csv)
    archive.unlink()  # second run must not need the archive any more
    second = extract(url="unused", archive_path=archive, raw_csv_path=raw_csv)

    assert raw_csv.exists()
    pd.testing.assert_frame_equal(first, second)
