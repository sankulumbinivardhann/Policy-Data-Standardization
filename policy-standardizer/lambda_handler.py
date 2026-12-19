# Owner: Member 3 | Layer: trigger (optional) | Purpose: run the pipeline when a CSV lands in S3.
"""OPTIONAL. Configure the S3 trigger on the landing/ prefix only, never on bronze/, otherwise the
pipeline's own bronze upload would trigger it again. pandas and pyarrow need a Lambda layer."""

import os
import urllib.parse

import boto3

from src.pipeline import run_pipeline

INPUT_DIR = "/tmp/input"  # /tmp is the only writable folder in Lambda


def handler(event, context):
    """Download the uploaded CSV to /tmp/input and run the pipeline on it (S3 + RDS PostgreSQL)."""
    s3_event = event["Records"][0]["s3"]
    bucket = s3_event["bucket"]["name"]
    key = urllib.parse.unquote_plus(s3_event["object"]["key"])  # S3 sends keys URL-encoded
    os.makedirs(INPUT_DIR, exist_ok=True)
    for old_file in os.listdir(INPUT_DIR):  # Lambda may reuse /tmp, so clear earlier files
        os.remove(os.path.join(INPUT_DIR, old_file))
    boto3.client("s3").download_file(bucket, key, os.path.join(INPUT_DIR, os.path.basename(key)))
    summary = run_pipeline([INPUT_DIR], storage_mode="s3", db_mode="postgres")
    return {"files": len(summary), "summary": summary}
