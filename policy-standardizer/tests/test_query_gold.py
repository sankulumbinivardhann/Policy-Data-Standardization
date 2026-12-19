# Owner: Member 3 | Layer: Gold | Purpose: every check in sql/gold_queries.sql runs and returns sensible rows.

import pytest

from src import db_loader, query_gold, s3_io, settings
from src.pipeline import run_pipeline


@pytest.fixture
def gold_conn(tmp_path, monkeypatch):
    """Load the main dataset into a temporary SQLite gold database and return a connection."""
    monkeypatch.setattr(settings, "SQLITE_PATH", str(tmp_path / "gold.db"))
    old_mode, old_dir = s3_io.storage_mode, s3_io.lake_dir
    s3_io.configure(mode="local", local_dir=str(tmp_path))
    run_pipeline(["data/input", "data/demo"], storage_mode="local", db_mode="sqlite")
    conn = db_loader.get_connection("sqlite")
    yield conn
    conn.close()
    s3_io.configure(mode=old_mode, local_dir=old_dir)


def test_every_check_runs(gold_conn):
    """All named checks execute without SQL errors."""
    queries = query_gold.load_queries()
    assert "latest_run_summary" in queries and "find_policy" in queries
    for name, query in queries.items():
        assert query["description"], f"{name} has no description"
        query_gold.run_query(gold_conn, query["sql"], policy_id="P1001")


def test_latest_run_summary_matches_the_load(gold_conn):
    sql = query_gold.load_queries()["latest_run_summary"]["sql"]
    columns, rows = query_gold.run_query(gold_conn, sql)
    totals = {col: sum(r[columns.index(col)] for r in rows) for col in ("rows_in", "valid_rows", "rejected_rows")}
    assert totals == {"rows_in": 62, "valid_rows": 38, "rejected_rows": 24}


def test_find_policy_reports_loaded_and_rejected(gold_conn):
    """P1001 is loaded once and its duplicate is rejected; P2002 is rejected for its premium."""
    sql = query_gold.load_queries()["find_policy"]["sql"]
    _, p1001 = query_gold.run_query(gold_conn, sql, policy_id="P1001")
    assert sorted(row[0] for row in p1001) == ["loaded", "rejected"]
    _, p2002 = query_gold.run_query(gold_conn, sql, policy_id="P2002")
    assert p2002[0][0] == "rejected" and "not numeric" in p2002[0][4]


def test_find_policy_needs_an_id(gold_conn):
    sql = query_gold.load_queries()["find_policy"]["sql"]
    with pytest.raises(ValueError):
        query_gold.run_query(gold_conn, sql)


def test_result_is_saved_as_png_image(gold_conn, tmp_path, monkeypatch):
    """--image draws the result table into query_results/<check>.png."""
    monkeypatch.setattr(query_gold, "IMAGE_DIR", str(tmp_path / "images"))
    query = query_gold.load_queries()["latest_run_summary"]
    columns, rows = query_gold.run_query(gold_conn, query["sql"])
    path = query_gold.save_table_image("latest_run_summary", query["description"], columns, rows)
    with open(path, "rb") as f:
        assert f.read(8) == b"\x89PNG\r\n\x1a\n"  # the standard PNG file signature
