-- Owner: Member 3 | Layer: Gold (Athena) | Purpose: business checks to run in the Athena query editor.
-- Select database "policy_gold" and workgroup "policy-standardizer-wg", paste one query, click Run.

-- 1. Per-file result of the most recent run
SELECT run_id, source_file, region, rows_in, valid_rows, rejected_rows, reconciliation, top_error
FROM processing_summary
WHERE run_id = (SELECT MAX(run_id) FROM processing_summary)
ORDER BY source_file;

-- 2. One line per pipeline run, newest first
SELECT run_id, COUNT(*) AS files, SUM(rows_in) AS rows_in, SUM(valid_rows) AS valid_rows,
       SUM(rejected_rows) AS rejected_rows,
       SUM(CASE WHEN reconciliation = 'PASS' THEN 0 ELSE 1 END) AS files_not_passed
FROM processing_summary
GROUP BY run_id
ORDER BY run_id DESC;

-- 3. Files that did not reconcile or could not be read (normally no rows)
SELECT run_id, source_file, rows_in, valid_rows, rejected_rows, reconciliation, top_error
FROM processing_summary
WHERE reconciliation <> 'PASS';

-- 4. Every rejected record of the latest load, with the reason
SELECT source_file, source_row, policy_id, error_description, raw_record
FROM policy_rejected
WHERE run_id = (SELECT MAX(run_id) FROM policy_rejected)
ORDER BY source_file, source_row;

-- 5. Most common errors per region
SELECT region, error_description, COUNT(*) AS occurrences
FROM policy_rejected
GROUP BY region, error_description
ORDER BY occurrences DESC, region;

-- 6. Where one policy ended up (change the ID)
SELECT 'loaded' AS status, policy_id, region, source_file, dq_warnings AS details
FROM policy_master WHERE policy_id = 'P1013'
UNION ALL
SELECT 'rejected' AS status, policy_id, region, source_file, error_description AS details
FROM policy_rejected WHERE policy_id = 'P1013';

-- 7. Loaded policies and total premium per region
SELECT region, COUNT(*) AS policies, SUM(premium_amount) AS total_premium
FROM policy_master
GROUP BY region
ORDER BY region;

-- 8. Premium by region and policy type (the gold view)
SELECT * FROM vw_premium_by_region_type ORDER BY region, policy_type;

-- 9. Policies starting each month, per region
SELECT region, date_trunc('month', policy_start_date) AS start_month, COUNT(*) AS policies,
       SUM(premium_amount) AS premium
FROM policy_master
GROUP BY region, date_trunc('month', policy_start_date)
ORDER BY region, start_month;

-- 10. Original value behind a rejection, read from the JSON raw_record (Scotland premium column)
SELECT policy_id, json_extract_scalar(raw_record, '$.Premium_Amount') AS original_premium, error_description
FROM policy_rejected
WHERE source_file = 'Scotland_Policies.csv' AND error_description LIKE 'premium_amount%';
