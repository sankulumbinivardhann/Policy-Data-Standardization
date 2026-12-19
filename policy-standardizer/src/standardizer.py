# Owner: Member 2 | Layer: Silver | Purpose: normalize_record - clean text, numbers and dates.
"""Standardization runs BEFORE validation, so the rules always see clean, typed values."""

from datetime import datetime

# Fields that hold text in a standard record (everything except the parsed ones is cleaned)
TEXT_FIELDS = ["policy_id", "customer_id", "customer_name", "policy_type",
               "premium_amount", "policy_start_date", "city"]


def clean_text(value) -> str | None:
    """Trim spaces; empty or whitespace-only text becomes None."""
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def parse_amount(value) -> tuple[float | None, str | None]:
    """Turn "£1,250.00" into 1250.0. Returns (number, error_message)."""
    text = clean_text(value)
    if text is None:
        return None, None  # empty is reported later as "missing", not as a parse error
    cleaned = text.replace("£", "").replace(",", "").replace(" ", "")
    try:
        return float(cleaned), None
    except ValueError:
        return None, f"not numeric ('{text}')"


def parse_date(value, formats: list[str]) -> tuple[str | None, str | None]:
    """Try each allowed format and return an ISO "YYYY-MM-DD" string. Returns (date, error_message)."""
    text = clean_text(value)
    if text is None:
        return None, None
    for fmt in formats:
        try:
            return datetime.strptime(text, fmt).date().isoformat(), None
        except ValueError:
            continue  # wrong format, try the next one
    return None, f"invalid date ('{text}')"


def normalize_record(record: dict, rules: dict) -> dict:
    """Return a cleaned copy of one standard record, with parse_errors and warnings lists added."""
    result = dict(record)  # copy, so the caller's record is never changed
    result["parse_errors"] = []
    result["warnings"] = []
    for field in TEXT_FIELDS:
        result[field] = clean_text(result.get(field))
    for field in rules["numeric_fields"]:
        result[field], error = parse_amount(result[field])
        if error:
            result["parse_errors"].append(f"{field}: {error}")
    for field in rules["date_fields"]:
        result[field], error = parse_date(result[field], rules["date_formats"])
        if error:
            result["parse_errors"].append(f"{field}: {error}")
    for field in rules["title_case_fields"]:
        if result[field] is not None:
            result[field] = result[field].title()  # "property" -> "Property"
    return result
