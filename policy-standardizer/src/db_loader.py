# Owner: Member 3 | Layer: Gold | Purpose: load gold tables into PostgreSQL (Amazon RDS) or SQLite.
"""Requirements 8-9: valid records go to policy_master, invalid ones to policy_rejected with their
error descriptions. Every load is safe to re-run: nothing is ever duplicated."""

import json
import logging
import os
import sqlite3

from src import settings

logger = logging.getLogger(__name__)

SQL_DIR = os.path.join(os.path.dirname(__file__), "..", "sql")
GOLD_TABLES = {"policy_master", "policy_rejected", "processing_summary"}

MASTER_COLUMNS = ["policy_id", "customer_id", "customer_name", "policy_type", "premium_amount",
                  "policy_start_date", "city", "region", "source_file", "extra_attributes",
                  "dq_warnings", "run_id", "load_timestamp"]
REJECTED_COLUMNS = ["run_id", "region", "source_file", "source_row", "policy_id", "raw_record",
                    "error_description", "load_timestamp"]
SUMMARY_COLUMNS = ["run_id", "source_file", "region", "columns_detected", "column_names",
                   "fuzzy_matches", "unmapped_columns", "missing_standard_fields", "rows_in",
                   "valid_rows", "rejected_rows", "top_error", "reconciliation"]


def db_password() -> str:
    """Password from Secrets Manager if DB_SECRET_ID is set (RDS rotates it), otherwise from .env."""
    if not settings.DB_SECRET_ID:
        return settings.DB_PASSWORD
    import boto3  # only needed when the password lives in Secrets Manager
    client = boto3.client("secretsmanager", region_name=settings.AWS_REGION)
    secret = client.get_secret_value(SecretId=settings.DB_SECRET_ID)["SecretString"]
    return json.loads(secret)["password"]  # RDS stores {"username": ..., "password": ...}


def get_connection(db_mode: str):
    """Open a connection to PostgreSQL (settings from .env) or to the local SQLite file."""
    if db_mode == "postgres":
        import psycopg2  # only needed in postgres mode
        return psycopg2.connect(host=settings.DB_HOST, port=settings.DB_PORT, dbname=settings.DB_NAME,
                                user=settings.DB_USER, password=db_password(), connect_timeout=10)
    folder = os.path.dirname(settings.SQLITE_PATH)
    if folder:
        os.makedirs(folder, exist_ok=True)
    return sqlite3.connect(settings.SQLITE_PATH)


def placeholder(conn) -> str:
    """SQLite uses ? for parameters, psycopg2 uses %s. The rest of the SQL text is the same."""
    return "?" if isinstance(conn, sqlite3.Connection) else "%s"


def create_tables(conn, db_mode: str) -> None:
    """Run the matching DDL file (CREATE ... IF NOT EXISTS, so it is safe every time)."""
    file_name = "create_tables.sql" if db_mode == "postgres" else "create_tables_sqlite.sql"
    with open(os.path.join(SQL_DIR, file_name), encoding="utf-8") as f:
        ddl = f.read()
    if db_mode == "postgres":
        conn.cursor().execute(ddl)
    else:
        conn.executescript(ddl)


def upsert_sql(conn, table: str, columns: list[str], key_columns: list[str]) -> str:
    """Build INSERT ... ON CONFLICT (key) DO UPDATE, which works in both databases."""
    marks = ", ".join([placeholder(conn)] * len(columns))
    updates = ", ".join(f"{col} = excluded.{col}" for col in columns if col not in key_columns)
    return (f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({marks}) "
            f"ON CONFLICT ({', '.join(key_columns)}) DO UPDATE SET {updates}")


def to_row(record: dict, columns: list[str]) -> tuple:
    """Pick the columns in order; dict values (extra_attributes, raw_record) become JSON text."""
    return tuple(json.dumps(record.get(c)) if isinstance(record.get(c), dict) else record.get(c)
                 for c in columns)


def upsert_policies(conn, valid: list[dict]) -> int:
    """Insert or update valid policies on policy_id, so re-runs never create duplicates."""
    sql = upsert_sql(conn, "policy_master", MASTER_COLUMNS, ["policy_id"])
    conn.cursor().executemany(sql, [to_row(r, MASTER_COLUMNS) for r in valid])
    return len(valid)


def replace_rejected(conn, rejected: list[dict], source_files: list[str]) -> int:
    """Delete earlier rejected rows for these files, then insert the new ones (safe re-runs)."""
    cur = conn.cursor()
    ph = placeholder(conn)
    for source_file in source_files:
        cur.execute(f"DELETE FROM policy_rejected WHERE source_file = {ph}", (source_file,))
    marks = ", ".join([ph] * len(REJECTED_COLUMNS))
    sql = f"INSERT INTO policy_rejected ({', '.join(REJECTED_COLUMNS)}) VALUES ({marks})"
    cur.executemany(sql, [to_row(r, REJECTED_COLUMNS) for r in rejected])
    return len(rejected)


def save_summary(conn, summary_rows: list[dict]) -> None:
    """Store the processing summary, one row per (run_id, source_file)."""
    sql = upsert_sql(conn, "processing_summary", SUMMARY_COLUMNS, ["run_id", "source_file"])
    conn.cursor().executemany(sql, [to_row(r, SUMMARY_COLUMNS) for r in summary_rows])


def count_rows(conn, table: str) -> int:
    """Count rows in one gold table."""
    if table not in GOLD_TABLES:  # table names cannot be SQL parameters, so allow only known ones
        raise ValueError(f"Unknown table: {table}")
    cur = conn.cursor()
    cur.execute(f"SELECT COUNT(*) FROM {table}")
    return cur.fetchone()[0]


def fetch_table(conn, table: str) -> tuple[list[str], list[tuple]]:
    """Read a whole gold table: (column names, rows)."""
    if table not in GOLD_TABLES:  # table names cannot be SQL parameters, so allow only known ones
        raise ValueError(f"Unknown table: {table}")
    cur = conn.cursor()
    cur.execute(f"SELECT * FROM {table}")
    return [col[0] for col in cur.description], cur.fetchall()


def export_gold(db_mode: str | None = None) -> dict[str, tuple[list[str], list[tuple]]]:
    """Read every gold table after the load, so s3_io can write a copy for Athena."""
    conn = get_connection(db_mode or settings.DB_MODE)
    try:
        return {table: fetch_table(conn, table) for table in sorted(GOLD_TABLES)}
    finally:
        conn.close()


def load_gold(valid: list[dict], rejected: list[dict], summary_rows: list[dict],
              source_files: list[str], db_mode: str | None = None) -> dict:
    """Load all gold tables in one transaction and return the table row counts."""
    db_mode = db_mode or settings.DB_MODE
    conn = get_connection(db_mode)
    try:
        create_tables(conn, db_mode)
        upsert_policies(conn, valid)
        replace_rejected(conn, rejected, source_files)
        save_summary(conn, summary_rows)
        conn.commit()
        counts = {table: count_rows(conn, table) for table in sorted(GOLD_TABLES)}
        logger.info("Gold loaded (%s): %s", db_mode, counts)
        return counts
    except Exception:
        conn.rollback()  # all or nothing: never leave half a load behind
        raise
    finally:
        conn.close()
