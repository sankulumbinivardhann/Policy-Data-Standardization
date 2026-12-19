# Policy Data Standardization and Validation System

**Problem.** XYZ Reinsurance gets policy CSV files from UK regions (England, Scotland, Wales), and each region uses
different column names, orders and counts. Today every new format needs manual mapping and code changes.
This project is one metadata-driven pipeline that maps, standardizes, validates and loads any regional CSV with no per-region code.

## Architecture (Medallion: Bronze → Silver → Gold)

```mermaid
flowchart LR
    A[Regional CSV files<br/>England / Scotland / Wales / new regions] --> B

    subgraph BRONZE["BRONZE - Amazon S3 bronze/ (boto3)"]
        B[Raw files, unchanged<br/>+ JSON manifest with MD5]
    end

    B --> M1["Module 1: mapper.py<br/>detect structure, map columns<br/>schema_config.json + difflib"]
    M1 --> M2["Module 2: standardizer.py + validator.py<br/>normalize, then validate<br/>rules_config.json"]

    subgraph SILVER["SILVER - Amazon S3 silver/ (pandas + pyarrow)"]
        S1[valid/*.parquet]
        S2[rejected/*_rejected.csv<br/>with error_description]
    end

    M2 --> S1
    M2 --> S2
    S1 --> M3["Module 3: db_loader.py + report.py<br/>upsert + summary"]
    S2 --> M3

    subgraph GOLD["GOLD - Amazon RDS PostgreSQL (psycopg2)"]
        G1[(policy_master)]
        G2[(policy_rejected)]
        G3[(processing_summary)]
        G4[[vw_premium_by_region_type]]
        G5[S3 gold/reports/ summary CSV]
    end

    M3 --> G1
    M3 --> G2
    M3 --> G3
    G1 --> G4
    M3 --> G5
```

| Layer  | Holds | Rules |
|--------|-------|-------|
| Bronze | Original files, byte-for-byte | Never edited. Path has region and load date. Manifest records file name, region, rows, columns, MD5, ingest time. |
| Silver | Standardized, typed, validated records | Same columns for every region plus lineage. Valid as Parquet, rejected as CSV with `error_description` and `raw_record`. |
| Gold   | Business-ready tables | Upsert on `policy_id`, so re-runs never duplicate. Business users query only this layer. |

Storage layout (identical on S3 and locally):

```
bronze/region=<Region>/load_date=<YYYY-MM-DD>/<original_file_name>.csv
bronze/_manifest/load_date=<YYYY-MM-DD>/manifest_<run_id>.json
silver/valid/load_date=<YYYY-MM-DD>/<file_stem>.parquet
silver/rejected/load_date=<YYYY-MM-DD>/<file_stem>_rejected.csv
gold/reports/processing_summary_<run_id>.csv
```

## Team assumptions

| #  | Assumption |
|----|------------|
| A1 | Standard schema = the 7 fields (policy_id, customer_id, customer_name, policy_type, premium_amount, policy_start_date, city) + region, source_file, load_timestamp |
| A2 | Mandatory vs optional fields as in `config/rules_config.json` |
| A3 | Validation rules as in `config/rules_config.json` (premium numeric and > 0, real date, unique policy_id, allowed policy types) |
| A4 | Region comes from the file name (`England_Policies.csv` → England) |
| A5 | Missing optional values load as NULL; no invented customer IDs |
| A6 | Unmapped columns go into `extra_attributes` (JSON) |
| A7 | Cloud is AWS (S3 + RDS PostgreSQL + IAM); the repository is a SQL table |

## Setup

```bash
python -m venv venv
venv\Scripts\activate          # Windows   (Linux/Mac: source venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env         # Linux/Mac: cp .env.example .env
```

## Commands

```bash
# Run locally (default: files under lakehouse/, gold in lakehouse/gold.db)
python -m src.pipeline --input data/input
python -m src.pipeline --input data/input data/demo

# Run on AWS: set S3_BUCKET and DB_* in .env, then
python -m src.pipeline --input data/input data/demo --storage s3 --db postgres

# Tests (offline, local + SQLite)
pytest -q
```

AWS credentials come only from the default credential chain: the EC2 IAM role, `aws configure`, or
`AWS_PROFILE=<name>` in `.env`. No keys are ever written in code.

The RDS password is best left out of `.env` entirely: set `DB_SECRET_ID` to the Secrets Manager secret that RDS
created ("Manage master credentials in AWS Secrets Manager"). The loader reads the current password at connect
time, so RDS can rotate it without breaking the pipeline. `DB_PASSWORD` is only used when `DB_SECRET_ID` is empty.

## Dataset and expected results

The first 2 rows of each `data/input/` file come from the official problem statement; all other rows are synthetic
test data with seeded quality issues (missing IDs and names, bad premiums, invalid dates, duplicates, unknown types).

| Folder | Purpose |
|--------|---------|
| `data/input/` | Main run: England (6 columns), Scotland (6), Wales (5) |
| `data/demo/` | New region, Northern Ireland, onboarded by config change only |
| `data/shuffled/` | England with its columns in a different order |
| `data/wide/` | The three regions with extra region-specific columns (10, 12 and 8 columns) |

Run each line on a fresh `lakehouse/` folder:

| Command | Rows | Valid | Rejected |
|---------|------|-------|----------|
| `--input data/input` (England 21 → 13/8, Scotland 17 → 10/7, Wales 16 → 9/7) | 54 | 32 | 22 |
| `--input data/input data/demo` (Northern Ireland 8 → 6/2) | 62 | 38 | 24 |
| `--input data/shuffled` | 21 | 13 | 8 |
| `--input data/wide` | 54 | 32 | 22 |

`shuffled/` and `wide/` reuse the policy IDs of `input/`. Never run them together with `input/`, or their rows are
rejected as duplicates. Running the same command twice leaves `policy_master` and `policy_rejected` unchanged.
`tests/test_pipeline.py` checks all of these numbers automatically.

## Onboarding a new region (no code change)

1. Name the file `<Region>_<anything>.csv`, e.g. `NorthernIreland_Policies.csv`.
2. If a column name is not recognised, add it to the matching list in `config/schema_config.json`. Northern Ireland
   was onboarded this way: `ref_no`, `holder`, `gross_premium_gbp`, `inception` and `county` were added as aliases.
   Close spellings (e.g. "Policy Num" for "PolicyNo") are caught by fuzzy matching (cutoff 0.8) without any change.
3. Run the pipeline. The summary shows fuzzy matches, unmapped columns and missing fields for each file.

New business rules go in `config/rules_config.json` the same way; for example Liability and Marine were added to the
allowed policy types.

## AWS deployment steps

This is how the project is deployed (EC2 + cron, Amazon Linux 2023):

```mermaid
flowchart LR
    U[Regional offices] -->|upload CSV| L[S3 landing/]
    C[cron 02:00 IST] --> E[EC2 runner<br/>IAM role, no keys]
    L -->|aws s3 sync| E
    E -->|bronze / silver / gold reports| S[S3 bucket]
    E -->|password| SM[Secrets Manager]
    E -->|port 5432, private SG rule| R[(RDS PostgreSQL)]
```

1. **S3**: bucket with Block Public Access on, default encryption (SSE-S3) and versioning. New regional files are
   uploaded to the `landing/` prefix.
2. **RDS PostgreSQL**: created with "Manage master credentials in AWS Secrets Manager". The gold tables are created
   automatically by the first pipeline run (`CREATE ... IF NOT EXISTS`), so no manual `psql` step is needed.
3. **IAM role for EC2**: allows only `s3:ListBucket` on the bucket, `s3:GetObject` / `s3:PutObject` on its objects and
   `secretsmanager:GetSecretValue` on the RDS secret, plus the AWS managed policy `AmazonSSMManagedInstanceCore` so
   the server is reached with Session Manager (no SSH key, no open port 22).
4. **Security groups**: the EC2 group has no inbound rules. The RDS group allows port 5432 from the EC2 group.
5. **EC2**: launch Amazon Linux 2023 (`t4g.micro`) with the IAM role and paste `deploy/ec2_user_data.sh` as
   "User data" after replacing its `<...>` placeholders. On first boot it installs Python 3.11, clones this repo,
   installs the requirements, writes `.env` (no password, no access keys) and schedules
   `/home/ec2-user/run_pipeline.sh` with cron every night at 02:00 India time (20:30 UTC).
6. **Run on demand**: in Session Manager, `sudo -u ec2-user /home/ec2-user/run_pipeline.sh`.
   Logs from scheduled runs go to `/home/ec2-user/pipeline.log`; first-boot setup logs to `/var/log/policy-setup.log`.
7. **Update the code** on the server: `cd ~/Policy-Data-Standardization && git pull`.

Note: the server clock is UTC, so `run_id` values created on EC2 are in UTC, while runs from a laptop use local time.

**Optional Lambda trigger** (`lambda_handler.py`): set the S3 ObjectCreated trigger on a `landing/` prefix only
(never on `bronze/`, or the pipeline's own upload would re-trigger it). pandas and pyarrow are too large for a plain
Lambda zip, so they need a Lambda layer (e.g. the AWS SDK for pandas layer). The function also needs VPC access to RDS.

## Module ownership

| Member | Files | Requirements |
|--------|-------|--------------|
| Member 1 | `settings.py`, `mapper.py`, `pipeline.py`, `config/schema_config.json`, data files, `test_mapper.py` | 1-4: detect structure, recognise and map columns, rebuild records |
| Member 2 | `standardizer.py`, `validator.py`, `config/rules_config.json`, `test_validator.py` | 5-7: missing data, quality rules, valid/invalid split |
| Member 3 | `s3_io.py`, `db_loader.py`, `report.py`, `sql/`, `lambda_handler.py`, `test_loader_report.py` | 8-10: gold load, rejected records, summary |

Shared contracts: `tests/mock/mapped_records.json` (mapper output) and `tests/mock/validated_records.json`
(validator output) let each member work and test without waiting for the others.

## Decisions

- **Summary before gold load.** The spec lists the gold load before the summary, but `processing_summary` is
  itself a gold table, so `pipeline.py` builds the summary first, then loads gold, then writes the report CSV.
- **processing_summary keeps history.** Its key is `(run_id, source_file)`, so each run adds new summary rows.
  `policy_master` and `policy_rejected` stay the same size on re-runs.
- **Failed files.** A file that cannot be read gets a summary row with `reconciliation = FAILED` and the error in `top_error`.
- **Encoding.** Bronze CSVs are read as UTF-8 (byte-order mark removed); if that fails, as Windows cp1252, so a "£" saved by Excel still works.
- **`tests/__init__.py`** exists so plain `pytest` can import `src` from the project root.
- **Storage override.** `s3_io.configure()` switches between S3 and local at run time (used by `--storage` and by the tests).
- **Duplicates across files** are caught because all files are validated in one call; the first file (in the order of
  `--input`, then alphabetical) wins.
