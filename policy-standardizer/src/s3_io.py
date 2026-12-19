# Owner: Member 3 | Layer: Bronze / Silver / Gold files | Purpose: read and write the lake, on S3 or locally.
"""Every layer uses the same key layout. In S3 mode the key is an S3 object key; in local mode it is
a path under LOCAL_LAKE_DIR. So switching to the local backup changes nothing else in the code."""

import datetime
import decimal
import functools
import hashlib
import io
import json
import logging
import os

import pandas as pd

from src import settings

logger = logging.getLogger(__name__)

# Current storage choice. pipeline.py and the tests may change it with configure().
storage_mode = settings.STORAGE_MODE
lake_dir = settings.LOCAL_LAKE_DIR

STANDARD_COLUMNS = ["policy_id", "customer_id", "customer_name", "policy_type", "premium_amount",
                    "policy_start_date", "city", "region", "source_file", "source_row", "run_id",
                    "load_timestamp", "extra_attributes", "raw_record"]
SILVER_VALID_COLUMNS = STANDARD_COLUMNS + ["dq_warnings"]
SILVER_REJECTED_COLUMNS = STANDARD_COLUMNS + ["error_description"]


def configure(mode: str | None = None, local_dir: str | None = None) -> None:
    """Override the storage mode ("local" or "s3") and/or the local lake folder."""
    global storage_mode, lake_dir
    if mode:
        storage_mode = mode
    if local_dir:
        lake_dir = local_dir


@functools.lru_cache(maxsize=1)  # create the client once and reuse it for every file
def _s3_client():
    """Create an S3 client using the default credential chain (IAM role, aws configure, AWS_PROFILE)."""
    import boto3  # imported here so local mode works even without AWS set up
    return boto3.client("s3", region_name=settings.AWS_REGION)


def _write_bytes(key: str, data: bytes) -> str:
    """Save bytes under a key, on S3 or on local disk, and return the key."""
    if storage_mode == "s3":
        _s3_client().put_object(Bucket=settings.S3_BUCKET, Key=key, Body=data)
    else:
        path = os.path.join(lake_dir, key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
    logger.info("Wrote %s (%s)", key, storage_mode)
    return key


def _read_bytes(key: str) -> bytes:
    """Read the bytes stored under a key, from S3 or local disk."""
    if storage_mode == "s3":
        return _s3_client().get_object(Bucket=settings.S3_BUCKET, Key=key)["Body"].read()
    with open(os.path.join(lake_dir, key), "rb") as f:
        return f.read()


def file_md5(path: str) -> str:
    """MD5 checksum of a local file, recorded in the manifest to prove bronze is unchanged."""
    with open(path, "rb") as f:
        return hashlib.md5(f.read()).hexdigest()


def upload_to_bronze(local_path: str, region: str, load_date: str) -> str:
    """Copy a source file into bronze byte-for-byte and return its key."""
    key = f"bronze/region={region}/load_date={load_date}/{os.path.basename(local_path)}"
    with open(local_path, "rb") as f:
        return _write_bytes(key, f.read())


def read_bronze_csv(key: str) -> pd.DataFrame:
    """Read a bronze CSV with every value as text, so nothing is silently converted."""
    data = _read_bytes(key)
    try:
        text = data.decode("utf-8-sig")  # utf-8-sig also strips an Excel byte-order mark
    except UnicodeDecodeError:
        text = data.decode("cp1252")  # files saved by Excel on Windows (e.g. a "£" sign)
    return pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False)


def write_manifest(entries: list[dict], load_date: str, run_id: str) -> str:
    """Write the bronze manifest (one entry per file) as JSON."""
    key = f"bronze/_manifest/load_date={load_date}/manifest_{run_id}.json"
    return _write_bytes(key, json.dumps(entries, indent=2).encode("utf-8"))


def _records_to_frame(records: list[dict], columns: list[str]) -> pd.DataFrame:
    """Build a DataFrame with fixed columns; dict columns become JSON text."""
    rows = []
    for record in records:
        row = {col: record.get(col) for col in columns}
        row["extra_attributes"] = json.dumps(record.get("extra_attributes", {}))
        row["raw_record"] = json.dumps(record.get("raw_record", {}))
        rows.append(row)
    return pd.DataFrame(rows, columns=columns)


def write_silver(valid: list[dict], rejected: list[dict], source_file: str, load_date: str) -> tuple[str, str]:
    """Write one file's valid records as Parquet and rejected records as CSV (always both)."""
    stem = os.path.splitext(source_file)[0]
    valid_key = f"silver/valid/load_date={load_date}/{stem}.parquet"
    rejected_key = f"silver/rejected/load_date={load_date}/{stem}_rejected.csv"
    buffer = io.BytesIO()
    _records_to_frame(valid, SILVER_VALID_COLUMNS).to_parquet(buffer, engine="pyarrow", index=False)
    _write_bytes(valid_key, buffer.getvalue())
    rejected_csv = _records_to_frame(rejected, SILVER_REJECTED_COLUMNS).to_csv(index=False)
    _write_bytes(rejected_key, rejected_csv.encode("utf-8"))
    return valid_key, rejected_key


def write_report(summary_rows: list[dict], run_id: str) -> str:
    """Save the processing summary for business users as CSV in gold/reports/."""
    key = f"gold/reports/processing_summary_{run_id}.csv"
    return _write_bytes(key, pd.DataFrame(summary_rows).to_csv(index=False).encode("utf-8"))


def _plain_value(value):
    """Turn database values into types every engine reads the same way (for the Athena copy)."""
    if isinstance(value, dict):
        return json.dumps(value)  # PostgreSQL JSONB arrives as a dict
    if isinstance(value, decimal.Decimal):
        return float(value)  # PostgreSQL NUMERIC
    if isinstance(value, datetime.datetime):
        return value.isoformat()  # timestamps are kept as ISO text
    return value


def write_gold_tables(tables: dict[str, tuple[list[str], list[tuple]]]) -> list[str]:
    """Write each gold table as gold/<table>/<table>.parquet (overwritten every run) for Athena."""
    keys = []
    for table, (columns, rows) in tables.items():
        df = pd.DataFrame([[_plain_value(v) for v in row] for row in rows], columns=columns)
        for col in df.columns[df.dtypes == object]:  # text stays text even if a column is all empty,
            df[col] = df[col].astype("string")     # so Athena always sees the same column types
        if "policy_start_date" in df.columns:  # store as a real DATE in Parquet
            df["policy_start_date"] = pd.to_datetime(df["policy_start_date"]).dt.date
        buffer = io.BytesIO()
        df.to_parquet(buffer, engine="pyarrow", index=False)
        keys.append(_write_bytes(f"gold/{table}/{table}.parquet", buffer.getvalue()))
    return keys
