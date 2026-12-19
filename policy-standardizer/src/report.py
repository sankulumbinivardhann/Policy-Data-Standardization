# Owner: Member 3 | Layer: Gold | Purpose: processing summary for business users, with reconciliation.
"""Requirement 10: one summary row per source file. Reconciliation proves no record was lost:
rows_in must equal valid_rows + rejected_rows."""

from collections import Counter


def top_error(rejected_for_file: list[dict]) -> str:
    """The most common single error message in one file, or "" if nothing was rejected."""
    counter = Counter()
    for record in rejected_for_file:
        counter.update(record["error_description"].split("; "))
    return counter.most_common(1)[0][0] if counter else ""


def summary_row(profile: dict, mapping: dict, valid: list[dict], rejected: list[dict], run_id: str) -> dict:
    """Build the summary row for one successfully read file."""
    file_valid = [r for r in valid if r["source_file"] == profile["source_file"]]
    file_rejected = [r for r in rejected if r["source_file"] == profile["source_file"]]
    fuzzy = [f"{col}->{mapping['mapping'][col]}" for col, how in mapping["match_type"].items() if how == "fuzzy"]
    rows_in = profile["row_count"]
    return {
        "run_id": run_id,
        "source_file": profile["source_file"],
        "region": profile["region"],
        "columns_detected": profile["column_count"],
        "column_names": ", ".join(profile["columns"]),
        "fuzzy_matches": ", ".join(fuzzy),
        "unmapped_columns": ", ".join(mapping["unmapped"]),
        "missing_standard_fields": ", ".join(mapping["missing_fields"]),
        "rows_in": rows_in,
        "valid_rows": len(file_valid),
        "rejected_rows": len(file_rejected),
        "top_error": top_error(file_rejected),
        "reconciliation": "PASS" if rows_in == len(file_valid) + len(file_rejected) else "FAIL",
    }


def failed_row(source_file: str, region: str, error: str, run_id: str) -> dict:
    """Summary row for a file that could not be read at all."""
    return {"run_id": run_id, "source_file": source_file, "region": region, "columns_detected": 0,
            "column_names": "", "fuzzy_matches": "", "unmapped_columns": "", "missing_standard_fields": "",
            "rows_in": 0, "valid_rows": 0, "rejected_rows": 0, "top_error": error, "reconciliation": "FAILED"}


def build_summary(profiles: list[dict], mapping_reports: dict[str, dict], valid: list[dict],
                  rejected: list[dict], run_id: str, failures: list[dict] | None = None) -> list[dict]:
    """One row per source file; failures are files that could not be read ({source_file, region, error})."""
    rows = [summary_row(p, mapping_reports[p["source_file"]], valid, rejected, run_id) for p in profiles]
    for failure in failures or []:
        rows.append(failed_row(failure["source_file"], failure["region"], failure["error"], run_id))
    return rows


def format_summary_table(rows: list[dict]) -> str:
    """A fixed-width console table with a TOTAL line."""
    header = f"{'File':<30} {'Region':<16} {'Rows':>5} {'Valid':>6} {'Rejected':>9}  {'Recon':<7} Top error"
    lines = [header, "-" * len(header)]
    for r in rows:
        lines.append(f"{r['source_file']:<30} {r['region']:<16} {r['rows_in']:>5} {r['valid_rows']:>6} "
                     f"{r['rejected_rows']:>9}  {r['reconciliation']:<7} {r['top_error']}")
    totals = [sum(r[key] for r in rows) for key in ("rows_in", "valid_rows", "rejected_rows")]
    lines.append("-" * len(header))
    lines.append(f"{'TOTAL':<30} {'':<16} {totals[0]:>5} {totals[1]:>6} {totals[2]:>9}")
    return "\n".join(lines)
