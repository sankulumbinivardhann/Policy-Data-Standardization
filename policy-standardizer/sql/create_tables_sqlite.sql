-- Owner: Member 3 | Layer: Gold | Purpose: SQLite version of create_tables.sql (local backup database).

CREATE TABLE IF NOT EXISTS policy_master (
    policy_id          TEXT PRIMARY KEY,
    customer_id        TEXT,
    customer_name      TEXT NOT NULL,
    policy_type        TEXT NOT NULL,
    premium_amount     REAL NOT NULL CHECK (premium_amount > 0),
    policy_start_date  TEXT NOT NULL,
    city               TEXT,
    region             TEXT,
    source_file        TEXT,
    extra_attributes   TEXT,
    dq_warnings        TEXT,
    run_id             TEXT,
    load_timestamp     TEXT
);

CREATE TABLE IF NOT EXISTS policy_rejected (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id             TEXT,
    region             TEXT,
    source_file        TEXT,
    source_row         INTEGER,
    policy_id          TEXT,
    raw_record         TEXT,
    error_description  TEXT,
    load_timestamp     TEXT
);

CREATE TABLE IF NOT EXISTS processing_summary (
    run_id                   TEXT,
    source_file              TEXT,
    region                   TEXT,
    columns_detected         INTEGER,
    column_names             TEXT,
    fuzzy_matches            TEXT,
    unmapped_columns         TEXT,
    missing_standard_fields  TEXT,
    rows_in                  INTEGER,
    valid_rows               INTEGER,
    rejected_rows            INTEGER,
    top_error                TEXT,
    reconciliation           TEXT,
    PRIMARY KEY (run_id, source_file)
);

CREATE VIEW IF NOT EXISTS vw_premium_by_region_type AS
SELECT region,
       policy_type,
       COUNT(*)                         AS policies,
       SUM(premium_amount)              AS total_premium,
       ROUND(AVG(premium_amount), 2)    AS avg_premium
FROM policy_master
GROUP BY region, policy_type;
