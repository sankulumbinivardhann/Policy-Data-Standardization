# Owner: Member 2 | Layer: Silver | Purpose: validate_records - apply rules, split valid / rejected.
"""Requirements 5-7: find missing mandatory data, apply quality and business rules,
and separate valid records from invalid ones. All rules come from rules_config.json."""


def failed_fields(errors: list[str]) -> set[str]:
    """Return the field names that already have an error ("premium_amount: ..." -> "premium_amount")."""
    return {error.split(":")[0] for error in errors}


def check_mandatory(record: dict, rules: dict, skip: set[str]) -> list[str]:
    """Report mandatory fields that are empty, unless the field already has a parse error."""
    return [f"{field}: missing mandatory value"
            for field in rules["mandatory_fields"]
            if record.get(field) is None and field not in skip]


def check_positive(record: dict, rules: dict) -> list[str]:
    """Numbers in positive_fields must be greater than 0."""
    errors = []
    for field in rules["positive_fields"]:
        value = record.get(field)
        if value is not None and value <= 0:
            errors.append(f"{field}: must be greater than 0 (got {value})")
    return errors


def check_allowed_values(record: dict, rules: dict) -> list[str]:
    """Values must come from the allowed list, when one is configured for the field."""
    errors = []
    for field, allowed in rules.get("allowed_values", {}).items():
        value = record.get(field)
        if value is not None and value not in allowed:
            errors.append(f"{field}: '{value}' not in allowed values [{', '.join(allowed)}]")
    return errors


def check_optional_warnings(record: dict, rules: dict) -> list[str]:
    """Missing optional fields are allowed, but we note them as warnings."""
    return [f"{field}: not provided by source"
            for field in rules["optional_fields"] if record.get(field) is None]


def check_duplicates(record: dict, rules: dict, seen: dict[str, set]) -> list[str]:
    """The first record with a given unique value wins; later ones are duplicates."""
    errors = []
    for field in rules["unique_fields"]:
        value = record.get(field)
        if value is None:
            continue  # a missing ID is already reported by check_mandatory
        if value in seen[field]:
            errors.append(f"{field}: duplicate of an earlier record in this run")
        seen[field].add(value)
    return errors


def validate_records(records: list[dict], rules: dict) -> tuple[list[dict], list[dict]]:
    """Check every normalized record and return (valid, rejected)."""
    valid, rejected = [], []
    seen = {field: set() for field in rules["unique_fields"]}
    for record in records:
        errors = list(record.get("parse_errors", []))
        errors += check_mandatory(record, rules, failed_fields(errors))
        errors += check_positive(record, rules)
        errors += check_allowed_values(record, rules)
        errors += check_duplicates(record, rules, seen)
        warnings = list(record.get("warnings", [])) + check_optional_warnings(record, rules)
        # parse_errors / warnings are internal; the output gets one text column instead
        output = {k: v for k, v in record.items() if k not in ("parse_errors", "warnings")}
        if errors:
            output["error_description"] = "; ".join(errors)
            rejected.append(output)
        else:
            output["dq_warnings"] = "; ".join(warnings)
            valid.append(output)
    return valid, rejected
