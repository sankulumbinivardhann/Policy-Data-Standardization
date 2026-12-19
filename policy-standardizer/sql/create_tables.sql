-- Owner: Member 3 | Layer: Gold | Purpose: PostgreSQL (Amazon RDS) tables for the central policy repository.

CREATE TABLE IF NOT EXISTS policy_master (
    policy_id          VARCHAR(20) PRIMARY KEY,
    customer_id        VARCHAR(20),
    customer_name      VARCHAR(200) NOT NULL,
    policy_type        VARCHAR(50)  NOT NULL,
    premium_amount     NUMERIC(12,2) NOT NULL CHECK (premium_amount > 0),
    policy_start_date  DATE NOT NULL,
    city               VARCHAR(100),
    region             VARCHAR(50),
    source_file        VARCHAR(255),
    extra_attributes   JSONB,
    dq_warnings        TEXT,
    run_id             VARCHAR(20),
    load_timestamp     TIMESTAMP
);

CREATE TABLE IF NOT EXISTS policy_rejected (
    id                 SERIAL PRIMARY KEY,
    run_id             VARCHAR(20),
    region             VARCHAR(50),
    source_file        VARCHAR(255),
    source_row         INT,
    policy_id          VARCHAR(20),
    raw_record         JSONB,
    error_description  TEXT,
    load_timestamp     TIMESTAMP
);

CREATE TABLE IF NOT EXISTS processing_summary (
    run_id                   VARCHAR(20),
    source_file              VARCHAR(255),
    region                   VARCHAR(50),
    columns_detected         INT,
    column_names             TEXT,
    fuzzy_matches            TEXT,
    unmapped_columns         TEXT,
    missing_standard_fields  TEXT,
    rows_in                  INT,
    valid_rows               INT,
    rejected_rows            INT,
    top_error                TEXT,
    reconciliation           VARCHAR(10),
    PRIMARY KEY (run_id, source_file)
);

CREATE OR REPLACE VIEW vw_premium_by_region_type AS
SELECT region,
       policy_type,
       COUNT(*)                         AS policies,
       SUM(premium_amount)              AS total_premium,
       ROUND(AVG(premium_amount), 2)    AS avg_premium
FROM policy_master
GROUP BY region, policy_type;
