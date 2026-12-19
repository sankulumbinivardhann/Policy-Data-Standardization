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
    _, shuffled = map_file("data/shuffled/England_Policies_ColumnsShuffled.csv")
    strip = lambda rows: [{k: v for k, v in r.items() if k not in METADATA_KEYS} for r in rows]
    assert len(normal) == 21
    assert strip(normal) == strip(shuffled)


def test_new_region_is_onboarded_by_config_only():
    """Northern Ireland's own column names map through the aliases added to schema_config.json."""
    result, records = map_file("data/demo/NorthernIreland_Policies.csv")
    assert result["mapping"] == {"inception": "policy_start_date", "holder": "customer_name", "county": "city",
                                 "ref_no": "policy_id", "gross_premium_gbp": "premium_amount",
                                 "cover_type": "policy_type"}
    assert result["unmapped"] == []
    assert result["missing_fields"] == ["customer_id"]
    assert records[0]["region"] == "NorthernIreland"


def test_fuzzy_match_catches_close_spelling():
    """A header that is close to an alias, but not exact, is still mapped and marked "fuzzy"."""
    result = mapper.detect_and_map(["Policy Num"], SCHEMA)
    assert result["mapping"] == {"Policy Num": "policy_id"}
    assert result["match_type"] == {"Policy Num": "fuzzy"}


def test_wide_files_keep_extra_columns_out_of_standard_fields():
    """Region-specific extras go to extra_attributes; EndDate/ExpiryDate never become the start date."""
    expected_extras = {
        "England_Policies_wide.csv": ["BrokerCode", "EndDate", "Currency", "RiskPostcode"],
        "Scotland_Policies_wide.csv": ["Sales_Channel", "Sum_Insured", "End_Date", "Cover_Level",
                                       "Currency", "Postcode"],
        "Wales_Policies_wide.csv": ["ExpiryDate", "PaymentFrequency", "CurrencyCode"],
    }
    for file_name, extras in expected_extras.items():
        result, records = map_file(f"data/wide/{file_name}")
        assert result["unmapped"] == extras
        assert result["match_type"] and set(result["match_type"].values()) == {"exact"}
        assert set(records[0]["extra_attributes"]) == set(extras)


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
