"""Unit and data-integrity tests for the Australian Property Sales ETL pipeline."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from pipeline.config import PROCESSED_DIR
from pipeline.normalize import normalize_suburb_name, parse_int, parse_price, period_sort_key
from pipeline.nsw import classify_nsw_property, parse_nsw_contract_period
from pipeline.sa import parse_sa_table_rows


def test_normalize_suburb_name():
    assert normalize_suburb_name("  BONDI BEACH  ") == "Bondi Beach"
    assert normalize_suburb_name("MCMAHONS POINT") == "McMahons Point"
    assert normalize_suburb_name("ST KILDA (VIC)") == "St Kilda"
    assert normalize_suburb_name("O'CONNOR") == "O'Connor"
    assert normalize_suburb_name("PORT OF BRISBANE") == "Port of Brisbane"
    assert normalize_suburb_name("ST MARY'S") == "St Mary's"
    assert normalize_suburb_name("") == ""


def test_parse_price_and_int():
    assert parse_price("$1,250,000") == 1250000
    assert parse_price("864,750") == 864750
    assert parse_price(950000.4) == 950000
    assert parse_price("NA") is None
    assert parse_price("-") is None
    assert parse_price(0) is None
    assert parse_int("12") == 12
    assert parse_int("1,234") == 1234
    assert parse_int("-") is None


def test_period_sort_key():
    periods = ["2025-Q3", "2024-Q4", "2025-Q1", "2024-Q1"]
    assert sorted(periods, key=period_sort_key) == [
        "2024-Q1",
        "2024-Q4",
        "2025-Q1",
        "2025-Q3",
    ]
    assert sorted(["2025", "2019", "2021"], key=period_sort_key) == ["2019", "2021", "2025"]


def test_classify_nsw_property():
    assert (
        classify_nsw_property(
            {
                "Nature of property": "R",
                "Primary purpose (normalised)": "Residence",
                "Strata lot number": "",
                "Property unit number": "",
            }
        )
        == "house"
    )
    assert (
        classify_nsw_property(
            {
                "Nature of property": "R",
                "Primary purpose (normalised)": "Residence",
                "Strata lot number": "12",
                "Property unit number": "4",
            }
        )
        == "unit"
    )
    assert (
        classify_nsw_property(
            {
                "Nature of property": "V",
                "Primary purpose (normalised)": "Vacant land",
                "Strata lot number": "",
                "Property unit number": "",
            }
        )
        == "land"
    )
    assert (
        classify_nsw_property(
            {
                "Nature of property": "R",
                "Primary purpose (normalised)": "Commercial",
                "Strata lot number": "",
                "Property unit number": "",
            }
        )
        is None
    )


def test_parse_nsw_contract_period():
    assert parse_nsw_contract_period("2025-01-15") == (2025, 1)
    assert parse_nsw_contract_period("2025-08-22") == (2025, 3)
    assert parse_nsw_contract_period("2018-12-31") is None
    assert parse_nsw_contract_period("") is None


def test_parse_sa_table_rows():
    sample_rows = [
        ["City", "Suburb", "Sales\n3Q 2025", "Median\n3Q 2025", "Sales\n3Q 2026", "Median\n3Q 2026", "Median Change"],
        ["ADELAIDE", "NORTH ADELAIDE", "9", "2,000,000", "8", "1,800,000", "-10.0%"],
        ["ADELAIDE HILLS", "ASHTON", "", "", "", "", ""],
        ["", "METROPOLITAN ADELAIDE", "2000", "950,000", "2100", "975,000", "2.6%"],
    ]
    extracted = parse_sa_table_rows(sample_rows)
    assert len(extracted) == 2
    by_period = {period: (suburb, lga, price, sales) for suburb, lga, period, price, sales in extracted}
    assert by_period["2025-Q3"] == ("North Adelaide", "Adelaide", 2000000, 9)
    assert by_period["2026-Q3"] == ("North Adelaide", "Adelaide", 1800000, 8)


def test_processed_outputs_exist_and_valid():
    csv_path = PROCESSED_DIR / "suburb_prices.csv"
    json_path = PROCESSED_DIR / "dashboard_data.json"
    meta_path = PROCESSED_DIR / "metadata.json"

    if not csv_path.exists():
        pytest.skip("Processed data not generated yet")

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    assert set(meta["unique_suburbs"].keys()) == {"NSW", "SA", "VIC"}
    assert meta["unique_suburbs"]["NSW"] > 1500
    assert meta["unique_suburbs"]["VIC"] > 600
    assert meta["unique_suburbs"]["SA"] > 250

    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert len(payload["series"]) == meta["total_series"]
    assert "NSW" in payload["benchmarks"]
    assert "VIC" in payload["benchmarks"]
    assert "SA" in payload["benchmarks"]

    # Spot-check well-known suburbs across all 3 states
    lookup = {(item["st"], item["s"], item["t"], item["g"]): item for item in payload["series"]}
    assert ("NSW", "Bondi", "house", "annual") in lookup or ("NSW", "Bondi Beach", "house", "annual") in lookup
    assert ("VIC", "Abbotsford", "house", "annual") in lookup
    assert ("SA", "North Adelaide", "house", "quarterly") in lookup

    # Verify tidy CSV schema
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        assert reader.fieldnames == [
            "state",
            "suburb",
            "postcode",
            "lga",
            "property_type",
            "granularity",
            "period",
            "median_price",
            "sales_count",
            "source",
            "is_derived",
        ]
        first = next(reader)
        assert first["state"] in {"NSW", "VIC", "SA"}
        assert int(first["median_price"]) >= 50_000
