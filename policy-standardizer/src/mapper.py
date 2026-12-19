# Owner: Member 1 | Layer: Bronze -> Silver | Purpose: profile a file, detect and map its columns.
"""Requirements 1-4: identify file structure, recognise column names, map to the standard schema,
and rebuild every row as a standard record (a plain dict)."""

import difflib
import json
import logging
import re

import pandas as pd

logger = logging.getLogger(__name__)


def load_config(path: str) -> dict:
    """Read a JSON config file."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def normalize_header(name: str) -> str:
    """Lowercase and drop every non-alphanumeric character ("Policy_Number" -> "policynumber")."""
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def region_from_filename(file_name: str) -> str:
    """Take the text before the first underscore ("Scotland_Policies.csv" -> "Scotland")."""
    return file_name.split("_")[0]


def profile_file(df: pd.DataFrame, file_name: str) -> dict:
    """Describe the structure of one incoming file."""
    return {
        "source_file": file_name,
        "region": region_from_filename(file_name),
        "column_count": len(df.columns),
        "columns": list(df.columns),
        "row_count": len(df),
    }


def build_alias_lookup(config: dict) -> dict[str, str]:
    """Map every normalized alias (and each standard field name) to its standard field."""
    lookup = {}
    for field in config["standard_fields"]:
        lookup[normalize_header(field)] = field
        for alias in config["aliases"].get(field, []):
            lookup[normalize_header(alias)] = field
    return lookup


def match_column(column: str, lookup: dict[str, str], cutoff: float) -> tuple[str | None, str | None]:
    """Return (standard_field, "exact" | "fuzzy") for one column, or (None, None)."""
    normalized = normalize_header(column)
    if normalized in lookup:
        return lookup[normalized], "exact"
    # No exact alias: try a close spelling, e.g. "Policy Num" ~ "policyno"
    close = difflib.get_close_matches(normalized, list(lookup), n=1, cutoff=cutoff)
    if close:
        return lookup[close[0]], "fuzzy"
    return None, None


def detect_and_map(columns: list[str], config: dict) -> dict:
    """Decide which standard field each source column holds."""
    lookup = build_alias_lookup(config)
    result = {"mapping": {}, "match_type": {}, "unmapped": [], "missing_fields": []}
    for column in columns:
        field, how = match_column(column, lookup, config["fuzzy_match_cutoff"])
        # A standard field may only be filled from one column; extra matches stay unmapped
        if field is None or field in result["mapping"].values():
            result["unmapped"].append(column)
            continue
        result["mapping"][column] = field
        result["match_type"][column] = how
        if how == "fuzzy":
            logger.info("Fuzzy match: '%s' -> %s", column, field)
    used = set(result["mapping"].values())
    result["missing_fields"] = [f for f in config["standard_fields"] if f not in used]
    return result


def to_standard_records(df: pd.DataFrame, mapping_result: dict, profile: dict,
                        run_id: str, load_timestamp: str) -> list[dict]:
    """Rebuild every row of the file as a dict that follows the standard record contract."""
    # Mapped fields plus missing fields together make up every standard field
    standard_fields = list(mapping_result["mapping"].values()) + mapping_result["missing_fields"]
    records = []
    for row_number, row in enumerate(df.to_dict(orient="records"), start=1):
        record = {field: None for field in standard_fields}  # absent columns stay None
        for source_col, field in mapping_result["mapping"].items():
            record[field] = row[source_col]
        record.update({
            "region": profile["region"],
            "source_file": profile["source_file"],
            "source_row": row_number,
            "run_id": run_id,
            "load_timestamp": load_timestamp,
            "extra_attributes": {col: row[col] for col in mapping_result["unmapped"]},
            "raw_record": dict(row),
        })
        records.append(record)
    return records
