# Owner: Member 2 | Layer: Silver | Purpose: tests for the standardizer and validator.

import json

from src import mapper, standardizer, validator

RULES = mapper.load_config("config/rules_config.json")


def make_record(**overrides) -> dict:
    """A valid mapped record; pass keyword arguments to change single fields."""
    record = {"policy_id": "P9001", "customer_id": "C901", "customer_name": "Test User",
              "policy_type": "Property", "premium_amount": "1000", "policy_start_date": "2026-01-01",
              "city": "Leeds", "region": "England", "source_file": "test.csv", "source_row": 1,
              "run_id": "test_run", "load_timestamp": "2026-01-01T00:00:00",
              "extra_attributes": {}, "raw_record": {}}
    record.update(overrides)
    return record


def run(records: list[dict]) -> tuple[list[dict], list[dict]]:
    """Normalize, then validate, exactly like the pipeline does."""
    return validator.validate_records([standardizer.normalize_record(r, RULES) for r in records], RULES)


def test_official_samples_split_four_valid_two_rejected():
    """The 6 mock rows give 4 valid and 2 rejected records with the expected errors."""
    with open("tests/mock/mapped_records.json", encoding="utf-8") as f:
        valid, rejected = run(json.load(f))
    assert sorted(r["policy_id"] for r in valid) == ["P1001", "P1002", "P2001", "P3001"]
    errors = {r["policy_id"]: r["error_description"] for r in rejected}
    assert "not numeric" in errors["P2002"]
    assert "must be greater than 0" in errors["P3002"]
    assert "parse_errors" not in valid[0] and "warnings" not in valid[0]


def test_missing_name_is_rejected():
    _, rejected = run([make_record(customer_name="  ")])
    assert rejected[0]["error_description"] == "customer_name: missing mandatory value"


def test_bad_date_is_rejected_without_missing_error():
    """A field with a parse error is not also reported as missing."""
    _, rejected = run([make_record(policy_start_date="2026-13-45")])
    assert rejected[0]["error_description"] == "policy_start_date: invalid date ('2026-13-45')"


def test_duplicate_id_first_one_wins():
    valid, rejected = run([make_record(), make_record(source_row=2)])
    assert len(valid) == 1 and valid[0]["source_row"] == 1
    assert rejected[0]["error_description"] == "policy_id: duplicate of an earlier record in this run"


def test_disallowed_policy_type():
    _, rejected = run([make_record(policy_type="travel")])
    allowed = ", ".join(RULES["allowed_values"]["policy_type"])  # read from config, not hard-coded
    assert rejected[0]["error_description"] == f"policy_type: 'Travel' not in allowed values [{allowed}]"


def test_amount_and_date_formats_are_standardized():
    record = standardizer.normalize_record(
        make_record(premium_amount="1,750", policy_start_date="05/06/2026", policy_type="property"), RULES)
    assert record["premium_amount"] == 1750.0
    assert record["policy_start_date"] == "2026-06-05"
    assert record["policy_type"] == "Property"
    assert standardizer.parse_amount("£1,250.00") == (1250.0, None)


def test_missing_optional_field_is_a_warning_not_an_error():
    valid, _ = run([make_record(customer_id=None)])
    assert valid[0]["dq_warnings"] == "customer_id: not provided by source"


def test_normalize_does_not_change_the_input():
    original = make_record(customer_name="  Test User  ")
    standardizer.normalize_record(original, RULES)
    assert original["customer_name"] == "  Test User  "
