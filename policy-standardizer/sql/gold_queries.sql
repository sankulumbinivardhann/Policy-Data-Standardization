-- Owner: Member 3 | Layer: Gold | Purpose: standard checks business users run after each load.
-- Each query starts with "-- name: <query_name>" and a one-line description.
-- Run them with:  python -m src.query_gold <query_name>
-- The SQL works in both PostgreSQL (RDS) and SQLite (local backup).

-- name: latest_run_summary
-- Per-file result of the most recent run: rows in, valid, rejected, top error and reconciliation.
SELECT run_id, source_file, region, rows_in, valid_rows, rejected_rows, reconciliation, top_error
FROM processing_summary
WHERE run_id = (SELECT MAX(run_id) FROM processing_summary)
ORDER BY source_file;

-- name: run_history
-- One line per pipeline run, newest first.
SELECT run_id, COUNT(*) AS files, SUM(rows_in) AS rows_in, SUM(valid_rows) AS valid_rows,
       SUM(rejected_rows) AS rejected_rows,
       SUM(CASE WHEN reconciliation = 'PASS' THEN 0 ELSE 1 END) AS files_not_passed
FROM processing_summary
GROUP BY run_id
ORDER BY run_id DESC;

-- name: reconciliation_problems
-- Files that did not reconcile or could not be read (should normally return no rows).
SELECT run_id, source_file, region, rows_in, valid_rows, rejected_rows, reconciliation, top_error
FROM processing_summary
WHERE reconciliation <> 'PASS'
ORDER BY run_id DESC, source_file;

-- name: rejected_records
-- Every rejected record of the latest load, with the reason and the original row.
SELECT source_file, source_row, policy_id, error_description, raw_record
FROM policy_rejected
WHERE run_id = (SELECT MAX(run_id) FROM policy_rejected)
ORDER BY source_file, source_row;

-- name: error_counts
-- How often each error occurs, per region.
SELECT region, error_description, COUNT(*) AS occurrences
FROM policy_rejected
GROUP BY region, error_description
ORDER BY occurrences DESC, region;

-- name: find_policy
-- Where one policy ended up: loaded (with warnings) or rejected (with the reason). Needs --policy-id.
SELECT 'loaded' AS status, policy_id, region, source_file, dq_warnings AS details
FROM policy_master
WHERE policy_id = :policy_id
UNION ALL
SELECT 'rejected' AS status, policy_id, region, source_file, error_description AS details
FROM policy_rejected
WHERE policy_id = :policy_id;

-- name: policies_by_region
-- Number of loaded policies and total premium per region.
SELECT region, COUNT(*) AS policies, SUM(premium_amount) AS total_premium
FROM policy_master
GROUP BY region
ORDER BY region;

-- name: premium_by_region_type
-- Policies, total and average premium per region and policy type (the gold view).
SELECT region, policy_type, policies, total_premium, avg_premium
FROM vw_premium_by_region_type
ORDER BY region, policy_type;

-- name: data_quality_warnings
-- Loaded policies that have warnings, e.g. an optional field not provided by the source.
SELECT region, dq_warnings, COUNT(*) AS policies
FROM policy_master
WHERE dq_warnings <> ''
GROUP BY region, dq_warnings
ORDER BY region;

-- name: extra_attributes
-- Region-specific extra columns kept from the source files.
SELECT policy_id, region, extra_attributes
FROM policy_master
WHERE extra_attributes IS NOT NULL AND CAST(extra_attributes AS TEXT) <> '{}'
ORDER BY region, policy_id;
