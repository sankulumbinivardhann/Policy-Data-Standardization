-- Owner: Member 3 | Layer: Gold (Athena) | Purpose: Athena tables over the gold Parquet copies in S3.
-- The pipeline writes gold/<table>/<table>.parquet after every load, so these tables always show the latest
-- gold data (the same rows as RDS). Run each statement once in the Athena query editor, with the workgroup
-- "policy-standardizer-wg". Replace <your-bucket-name> with your bucket.

CREATE DATABASE IF NOT EXISTS policy_gold;

CREATE EXTERNAL TABLE IF NOT EXISTS policy_gold.policy_master (
    policy_id          string,
    customer_id        string,
    customer_name      string,
    policy_type        string,
    premium_amount     double,
    policy_start_date  date,
    city               string,
    region             string,
    source_file        string,
    extra_attributes   string COMMENT 'JSON text, read with json_extract_scalar',
    dq_warnings        string,
    run_id             string,
    load_timestamp     string
)
STORED AS PARQUET
LOCATION 's3://<your-bucket-name>/gold/policy_master/';

CREATE EXTERNAL TABLE IF NOT EXISTS policy_gold.policy_rejected (
    id                 bigint,
    run_id             string,
    region             string,
    source_file        string,
    source_row         bigint,
    policy_id          string,
    raw_record         string COMMENT 'JSON text of the original row',
    error_description  string,
    load_timestamp     string
)
STORED AS PARQUET
LOCATION 's3://<your-bucket-name>/gold/policy_rejected/';

CREATE EXTERNAL TABLE IF NOT EXISTS policy_gold.processing_summary (
    run_id                   string,
    source_file              string,
    region                   string,
    columns_detected         bigint,
    column_names             string,
    fuzzy_matches            string,
    unmapped_columns         string,
    missing_standard_fields  string,
    rows_in                  bigint,
    valid_rows               bigint,
    rejected_rows            bigint,
    top_error                string,
    reconciliation           string
)
STORED AS PARQUET
LOCATION 's3://<your-bucket-name>/gold/processing_summary/';

CREATE OR REPLACE VIEW policy_gold.vw_premium_by_region_type AS
SELECT region,
       policy_type,
       COUNT(*)                         AS policies,
       SUM(premium_amount)              AS total_premium,
       ROUND(AVG(premium_amount), 2)    AS avg_premium
FROM policy_gold.policy_master
GROUP BY region, policy_type;
