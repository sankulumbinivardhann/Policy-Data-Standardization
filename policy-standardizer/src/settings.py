# Owner: Member 1 | Layer: all | Purpose: read settings from .env / environment variables.
"""All configurable values live here, so no other module reads os.environ directly."""

import os

from dotenv import load_dotenv

# Load .env once. Real environment variables win over values in the file.
load_dotenv()

# Storage for bronze/silver/gold files: "local" or "s3"
STORAGE_MODE = os.getenv("STORAGE_MODE", "local")
LOCAL_LAKE_DIR = os.getenv("LOCAL_LAKE_DIR", "lakehouse")
S3_BUCKET = os.getenv("S3_BUCKET", "")
AWS_REGION = os.getenv("AWS_REGION", "ap-south-1")

# Gold database: "sqlite" or "postgres"
DB_MODE = os.getenv("DB_MODE", "sqlite")
SQLITE_PATH = os.getenv("SQLITE_PATH", "lakehouse/gold.db")
DB_HOST = os.getenv("DB_HOST", "")
DB_PORT = int(os.getenv("DB_PORT", "5432"))
DB_NAME = os.getenv("DB_NAME", "")
DB_USER = os.getenv("DB_USER", "")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")  # never hard-code; comes from .env only
# Optional: name/ARN of the AWS Secrets Manager secret RDS created for the master password.
# When set, the password is read from there at connect time, so it never sits in a file.
DB_SECRET_ID = os.getenv("DB_SECRET_ID", "")

# Metadata files that drive the pipeline
SCHEMA_CONFIG_PATH = os.getenv("SCHEMA_CONFIG_PATH", "config/schema_config.json")
RULES_CONFIG_PATH = os.getenv("RULES_CONFIG_PATH", "config/rules_config.json")
