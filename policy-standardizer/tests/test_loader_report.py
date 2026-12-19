# Owner: Member 3 | Layer: Gold | Purpose: tests for storage, gold loading and the summary report.

import json
import os

import pandas as pd
import pytest

from src import db_loader, report, s3_io, settings

with open("tests/mock/validated_records.json", encoding="utf-8") as f:
    MOCK = json.load(f)
VALID, REJECTED = MOCK["valid"], MOCK["rejected"]
FILES = ["England_Policies.csv", "Scotland_Policies.csv", "Wales_Policies.csv"]


@pytest.fixture
def temp_lake(tmp_path, monkeypatch):
    """Point local storage and the SQLite database at a temporary folder."""
    monkeypatch.setattr(settings, "SQLITE_PATH", str(tmp_path / "gold.db"))
    old_mode, old_dir = s3_io.storage_mode, s3_io.lake_dir
    s3_io.configure(mode="local", local_dir=str(tmp_path))
    yield tmp_path
    s3_io.configure(mode=old_mode, local_dir=old_dir)


def make_summary() -> list[dict]:
    """Build summary rows for the 3 official files from the mock records."""
    profiles = [{"source_file": f, "region": f.split("_")[0], "column_count": 6, "columns": [],
                 "row_count": 2} for f in FILES]
    mappings = {f: {"mapping": {}, "match_type": {}, "unmapped": [], "missing_fields": []} for f in FILES}
    return report.build_summary(profiles, mappings, VALID, REJECTED, "test_run")


def test_gold_load_twice_is_idempotent(temp_lake):
    """Loading the same data twice leaves the same row counts."""
    for _ in range(2):
        counts = db_loader.load_gold(VALID, REJECTED, make_summary(), FILES, db_mode="sqlite")
    assert counts["policy_master"] == 4
    assert counts["policy_rejected"] == 2
    assert counts["processing_summary"] == 3


def test_every_summary_row_reconciles():
    rows = make_summary()
    assert all(r["reconciliation"] == "PASS" for r in rows)
    scotland = next(r for r in rows if r["region"] == "Scotland")
    assert scotland["top_error"] == "premium_amount: not numeric ('ABC')"
    assert "TOTAL" in report.format_summary_table(rows)


def test_write_silver_creates_parquet_and_csv(temp_lake):
    valid_key, rejected_key = s3_io.write_silver(
        [r for r in VALID if r["region"] == "Scotland"], [r for r in REJECTED if r["region"] == "Scotland"],
        "Scotland_Policies.csv", "2026-01-01")
    assert valid_key == "silver/valid/load_date=2026-01-01/Scotland_Policies.parquet"
    assert rejected_key == "silver/rejected/load_date=2026-01-01/Scotland_Policies_rejected.csv"
    assert len(pd.read_parquet(temp_lake / valid_key)) == 1
    rejected = pd.read_csv(temp_lake / rejected_key)
    assert "error_description" in rejected.columns and len(rejected) == 1


def test_write_silver_writes_empty_files_too(temp_lake):
    """A file with no rejected rows still gets a rejected CSV with the right columns."""
    _, rejected_key = s3_io.write_silver(VALID[:1], [], "England_Policies.csv", "2026-01-01")
    assert os.path.exists(temp_lake / rejected_key)
    assert list(pd.read_csv(temp_lake / rejected_key).columns) == s3_io.SILVER_REJECTED_COLUMNS
