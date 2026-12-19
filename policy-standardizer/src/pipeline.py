# Owner: Member 1 | Layer: all (Bronze -> Silver -> Gold) | Purpose: main entry point, runs every layer.
"""Usage: python -m src.pipeline --input data/input [data/demo ...] [--storage local|s3] [--db sqlite|postgres]"""

import argparse
import glob
import logging
import os
from datetime import datetime, timezone

from src import db_loader, mapper, report, s3_io, settings, standardizer, validator

logger = logging.getLogger("pipeline")


def collect_files(input_dirs: list[str]) -> list[str]:
    """CSV files from each folder in the order given, sorted by name inside each folder."""
    files = []
    for folder in input_dirs:
        files += sorted(glob.glob(os.path.join(folder, "*.csv")))
    return files


def ingest_to_bronze(files: list[str], load_date: str, ingest_time: str) -> tuple[list, list, list]:
    """Copy each file to bronze, read it back from bronze and profile it. Returns (frames, manifest, failures)."""
    frames, manifest, failures = [], [], []
    for path in files:
        file_name = os.path.basename(path)
        region = mapper.region_from_filename(file_name)
        try:
            key = s3_io.upload_to_bronze(path, region, load_date)
            df = s3_io.read_bronze_csv(key)  # process what is in bronze, not the local input copy
            profile = mapper.profile_file(df, file_name)
        except Exception as error:  # one bad file must never stop the whole run
            logger.error("FAILED to read %s: %s", file_name, error)
            failures.append({"source_file": file_name, "region": region, "error": str(error)})
            continue
        frames.append((df, profile))
        manifest.append({"file_name": file_name, "region": region, "bronze_key": key,
                         "row_count": profile["row_count"], "column_count": profile["column_count"],
                         "columns": profile["columns"], "md5": s3_io.file_md5(path), "ingest_time": ingest_time})
    return frames, manifest, failures


def map_all(frames: list, schema: dict, run_id: str, load_timestamp: str) -> tuple[list[dict], dict]:
    """Map every file to the standard schema. Returns (all records, mapping report per file)."""
    records, mapping_reports = [], {}
    for df, profile in frames:
        result = mapper.detect_and_map(profile["columns"], schema)
        logger.info("%s: mapped %s, unmapped %s, missing %s", profile["source_file"],
                    result["mapping"], result["unmapped"], result["missing_fields"])
        mapping_reports[profile["source_file"]] = result
        records += mapper.to_standard_records(df, result, profile, run_id, load_timestamp)
    return records, mapping_reports


def write_silver_layer(profiles: list[dict], valid: list[dict], rejected: list[dict], load_date: str) -> None:
    """Write one valid Parquet file and one rejected CSV per source file."""
    for profile in profiles:
        name = profile["source_file"]
        s3_io.write_silver([r for r in valid if r["source_file"] == name],
                           [r for r in rejected if r["source_file"] == name], name, load_date)


def run_pipeline(input_dirs: list[str], storage_mode: str | None = None, db_mode: str | None = None) -> list[dict]:
    """Run Bronze -> Silver -> Gold for every CSV in the input folders and return the summary rows."""
    s3_io.configure(mode=storage_mode)
    db_mode = db_mode or settings.DB_MODE
    # UTC everywhere, so run IDs from a laptop and from EC2 sort in true time order
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    run_id, load_date, load_timestamp = now.strftime("%Y%m%d_%H%M%S"), now.strftime("%Y-%m-%d"), now.isoformat()
    logger.info("Run %s started (storage=%s, db=%s)", run_id, s3_io.storage_mode, db_mode)

    files = collect_files(input_dirs)
    logger.info("Step 1 - Bronze: ingesting %d files", len(files))
    frames, manifest, failures = ingest_to_bronze(files, load_date, load_timestamp)
    s3_io.write_manifest(manifest, load_date, run_id)
    profiles = [profile for _, profile in frames]

    logger.info("Step 2 - Mapping columns to the standard schema")
    records, mapping_reports = map_all(frames, mapper.load_config(settings.SCHEMA_CONFIG_PATH), run_id, load_timestamp)

    logger.info("Step 3 - Standardizing and validating %d records", len(records))
    rules = mapper.load_config(settings.RULES_CONFIG_PATH)
    normalized = [standardizer.normalize_record(r, rules) for r in records]
    valid, rejected = validator.validate_records(normalized, rules)  # one call, so cross-file duplicates are caught

    logger.info("Step 4 - Silver: %d valid, %d rejected", len(valid), len(rejected))
    write_silver_layer(profiles, valid, rejected, load_date)

    # The summary is built before the gold load because processing_summary is itself a gold table
    summary = report.build_summary(profiles, mapping_reports, valid, rejected, run_id, failures)
    logger.info("Step 5 - Gold: loading %s", db_mode)
    db_loader.load_gold(valid, rejected, summary, [p["source_file"] for p in profiles], db_mode)
    # Same gold tables as Parquet in S3, so they can be queried with Amazon Athena
    s3_io.write_gold_tables(db_loader.export_gold(db_mode))
    s3_io.write_report(summary, run_id)
    print("\n" + report.format_summary_table(summary) + "\n")
    return summary


def main() -> None:
    """Parse command-line arguments and run the pipeline."""
    parser = argparse.ArgumentParser(description="Policy Data Standardization pipeline")
    parser.add_argument("--input", nargs="+", required=True, help="one or more folders of regional CSV files")
    parser.add_argument("--storage", choices=["local", "s3"], help="override STORAGE_MODE")
    parser.add_argument("--db", choices=["sqlite", "postgres"], help="override DB_MODE")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    run_pipeline(args.input, storage_mode=args.storage, db_mode=args.db)


if __name__ == "__main__":
    main()
