# Owner: Member 1 | Layer: Bronze -> Silver | Purpose: tests for structure detection and column mapping.

import pandas as pd

from src import mapper

SCHEMA = mapper.load_config("config/schema_config.json")
METADATA_KEYS = {"source_file", "source_row", "region", "run_id", "load_timestamp", "raw_record"}


def map_file(path: str) -> tuple[dict, list[dict]]:
    """Read one CSV and return (mapping result, standard records)."""
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    profile = mapper.profile_file(df, path.split("/")[-1])
    result = mapper.detect_and_map(profile["columns"], SCHEMA)
    return result, mapper.to_standard_records(df, result, profile, "test_run", "2026-01-01T00:00:00")


def test_official_files_map_every_column():
    """Every column in the three official samples maps to the right standard field."""
    england, _ = map_file("data/input/England_Policies.csv")
    scotland, _ = map_file("data/input/Scotland_Policies.csv")
    wales, _ = map_file("data/input/Wales_Policies.csv")
    assert england["mapping"] == {"PolicyID": "policy_id", "CustomerID": "customer_id",
                                  "CustomerName": "customer_name", "PolicyType": "policy_type",
                                  "Premium": "premium_amount", "StartDate": "policy_start_date"}
    assert scotland["mapping"] == {"Customer_Name": "customer_name", "Policy_Number": "policy_id",
                                   "Premium_Amount": "premium_amount", "Insurance_Type": "policy_type",
                                   "Effective_Date": "policy_start_date", "City": "city"}
    assert wales["mapping"] == {"PolicyNo": "policy_id", "InsuredName": "customer_name",
                                "PolicyCategory": "policy_type", "AnnualPremium": "premium_amount",
                                "CommencementDate": "policy_start_date"}
    for result in (england, scotland, wales):
        assert result["unmapped"] == []


def test_shuffled_columns_give_identical_records():
    """Column order must not matter: the shuffled England file gives the same records."""
    _, normal = map_file("data/input/England_Policies.csv")
    _, shuffled = map_file("tests/fixtures/England_Policies_shuffled.csv")
    strip = lambda rows: [{k: v for k, v in r.items() if k not in METADATA_KEYS} for r in rows]
    assert strip(normal) == strip(shuffled)


def test_new_region_uses_fuzzy_match_and_keeps_extra_column():
    """Northern Ireland: "Policy Num" is a fuzzy match and "County" goes to extra_attributes."""
    result, records = map_file("data/demo/NorthernIreland_Policies.csv")
    assert result["mapping"]["Policy Num"] == "policy_id"
    assert result["match_type"]["Policy Num"] == "fuzzy"
    assert result["unmapped"] == ["County"]
    assert records[0]["extra_attributes"] == {"County": "Antrim"}
    assert records[0]["region"] == "NorthernIreland"


def test_scotland_reports_missing_customer_id():
    """Scotland has no customer ID column, so it is listed as missing."""
    result, records = map_file("data/input/Scotland_Policies.csv")
    assert "customer_id" in result["missing_fields"]
    assert records[0]["customer_id"] is None


def test_each_standard_field_mapped_only_once():
    """A second column that matches an already-used field stays unmapped."""
    result = mapper.detect_and_map(["PolicyID", "PolicyNo", "Premium"], SCHEMA)
    assert result["mapping"] == {"PolicyID": "policy_id", "Premium": "premium_amount"}
    assert result["unmapped"] == ["PolicyNo"]


def test_helpers():
    """Header normalization and region detection."""
    assert mapper.normalize_header("Policy_Number") == "policynumber"
    assert mapper.region_from_filename("Scotland_Policies.csv") == "Scotland"
