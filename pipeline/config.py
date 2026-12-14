"""Configuration, source endpoints, and attribution metadata for NSW, VIC, and SA."""

from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"

USER_AGENT = "AustralianPropertyDashboard/1.0 (+https://github.com/jphua-agent/australian-property-dashboard)"

# Source endpoints
NSW_ARCHIVE_URL = "https://nswpropertysalesdata.com/data/archive.zip"

VIC_DATASETS = {
    "house": {
        "versions_url": "https://publicdata.au/d/vic-median-house-prices-by-suburb/versions.json",
        "csv_url": "https://publicdata.au/d/vic-median-house-prices-by-suburb/latest/data.csv",
    },
    "unit": {
        "versions_url": "https://publicdata.au/d/vic-median-unit-prices-by-suburb/versions.json",
        "csv_url": "https://publicdata.au/d/vic-median-unit-prices-by-suburb/latest/data.csv",
    },
    "land": {
        "versions_url": "https://publicdata.au/d/vic-median-vacant-land-prices-by-suburb/versions.json",
        "csv_url": "https://publicdata.au/d/vic-median-vacant-land-prices-by-suburb/latest/data.csv",
    },
}

SA_CKAN_PACKAGE_URL = (
    "https://data.sa.gov.au/data/api/3/action/package_show?id=metro-median-house-sales"
)

# Filtering & aggregation thresholds
MIN_VALID_PRICE = 50_000
MAX_VALID_PRICE = 50_000_000
NSW_MIN_YEAR = 2019
NSW_MIN_SALES_ANNUAL = 3
NSW_MIN_SALES_QUARTERLY = 2

SOURCE_METADATA = {
    "NSW": {
        "name": "Valuation NSW (Valuer General NSW) Bulk Property Sales Information",
        "access_via": "nswpropertysalesdata.com (cleaned community CSV pipeline)",
        "official_url": "https://www.valuergeneral.nsw.gov.au/design/bulk_psi_content/bulk_psi",
        "mirror_url": "https://nswpropertysalesdata.com/",
        "license": "Creative Commons Attribution (Valuation NSW)",
        "coverage": "All NSW suburbs — individual settled sales aggregated to annual & quarterly medians (houses, units, vacant land)",
        "granularities": ["annual", "quarterly"],
        "property_types": ["house", "unit", "land"],
    },
    "VIC": {
        "name": "Valuer-General Victoria — Victorian Property Sales Report",
        "access_via": "publicdata.au (CC BY 4.0 republication of DataVic time series)",
        "official_url": "https://discover.data.vic.gov.au/dataset/victorian-property-sales-report-median-house-by-suburb-time-series",
        "mirror_url": "https://publicdata.au/d/vic-median-house-prices-by-suburb/",
        "license": "CC BY 4.0 (Department of Transport and Planning, State of Victoria)",
        "coverage": "All Victorian suburbs & towns — 10+ year annual medians (houses, units, vacant land)",
        "granularities": ["annual"],
        "property_types": ["house", "unit", "land"],
    },
    "SA": {
        "name": "South Australia Office of the Valuer-General — Metro Median House Sales",
        "access_via": "Data.SA CKAN Open Data API (direct)",
        "official_url": "https://data.sa.gov.au/data/dataset/metro-median-house-sales",
        "mirror_url": "https://data.sa.gov.au/data/dataset/metro-median-house-sales",
        "license": "CC BY 4.0 (Department for Housing and Urban Development, Government of South Australia)",
        "coverage": "Metropolitan Adelaide suburbs — quarterly median house prices & sales counts (2015–2026) with derived annual rollups",
        "granularities": ["quarterly", "annual"],
        "property_types": ["house"],
    },
}
