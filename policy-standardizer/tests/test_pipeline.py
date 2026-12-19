# Owner: Member 1 | Layer: all (Bronze -> Silver -> Gold) | Purpose: end-to-end runs on the project dataset.
"""Runs the whole pipeline (local storage + SQLite in a temporary folder) and checks the expected
results for the project dataset. Each run gets a fresh lake, because shuffled/ and wide/ reuse input/'s IDs."""

import pytest

from src import db_loader, s3_io, settings
from src.pipeline import run_pipeline

# (input folders, expected {file: (rows_in, valid, rejected)})
EXPECTED_RUNS = {
    "input": (["data/input"], {"England_Policies.csv": (21, 13, 8), "Scotland_Policies.csv": (17, 10, 7),
                               "Wales_Policies.csv": (16, 9, 7)}),
    "input+demo": (["data/input", "data/demo"], {"England_Policies.csv": (21, 13, 8),
                                                 "Scotland_Policies.csv": (17, 10, 7),
                                                 "Wales_Policies.csv": (16, 9, 7),
                                                 "NorthernIreland_Policies.csv": (8, 6, 2)}),
    "shuffled": (["data/shuffled"], {"England_Policies_ColumnsShuffled.csv": (21, 13, 8)}),
    "wide": (["data/wide"], {"England_Policies_wide.csv": (21, 13, 8), "Scotland_Policies_wide.csv": (17, 10, 7),
                             "Wales_Policies_wide.csv": (16, 9, 7)}),
}


@pytest.fixture
def fresh_lake(tmp_path, monkeypatch):
    """A new, empty local lake and SQLite database for every run."""
    monkeypatch.setattr(settings, "SQLITE_PATH", str(tmp_path / "gold.db"))
    old_mode, old_dir = s3_io.storage_mode, s3_io.lake_dir
    s3_io.configure(mode="local", local_dir=str(tmp_path))
    yield tmp_path
    s3_io.configure(mode=old_mode, local_dir=old_dir)


@pytest.mark.parametrize("run_name", EXPECTED_RUNS)
def test_expected_results_per_file(fresh_lake, run_name):
    """Every file gives the expected row, valid and rejected counts, and reconciles."""
    folders, expected = EXPECTED_RUNS[run_name]
    summary = run_pipeline(folders, storage_mode="local", db_mode="sqlite")
    got = {row["source_file"]: (row["rows_in"], row["valid_rows"], row["rejected_rows"]) for row in summary}
    assert got == expected
    assert all(row["reconciliation"] == "PASS" for row in summary)


def test_rerun_does_not_duplicate_gold_rows(fresh_lake):
    """Running the same input twice leaves policy_master and policy_rejected unchanged."""
    for _ in range(2):
        run_pipeline(["data/input", "data/demo"], storage_mode="local", db_mode="sqlite")
    conn = db_loader.get_connection("sqlite")
    try:
        assert db_loader.count_rows(conn, "policy_master") == 38
        assert db_loader.count_rows(conn, "policy_rejected") == 24
    finally:
        conn.close()


def test_gold_tables_are_copied_to_parquet_for_athena(fresh_lake):
    """After the load, every gold table is also written as gold/<table>/<table>.parquet."""
    import pandas as pd
    run_pipeline(["data/input", "data/demo"], storage_mode="local", db_mode="sqlite")
    master = pd.read_parquet(fresh_lake / "gold/policy_master/policy_master.parquet")
    rejected = pd.read_parquet(fresh_lake / "gold/policy_rejected/policy_rejected.parquet")
    summary = pd.read_parquet(fresh_lake / "gold/processing_summary/processing_summary.parquet")
    assert (len(master), len(rejected), len(summary)) == (38, 24, 4)
    assert str(master["policy_start_date"].iloc[0]).count("-") == 2  # stored as a date
