"""South Australia Valuer-General Metro Median House Sales ingestion via Data.SA CKAN API."""

from __future__ import annotations

import csv
import io
import json
import re
import urllib.request
from collections import defaultdict
from pathlib import Path

import openpyxl

from .config import MAX_VALID_PRICE, MIN_VALID_PRICE, RAW_DIR, SA_CKAN_PACKAGE_URL, USER_AGENT
from .normalize import SuburbPriceRecord, normalize_suburb_name, parse_int, parse_price

_PERIOD_HEADER_RE = re.compile(r"([1-4])\s*Q\s*(20\d{2})", re.IGNORECASE)
_NAME_QUARTER_RE = re.compile(r"Q([1-4])\s*(20\d{2})", re.IGNORECASE)
_EXCLUDED_SUBURBS = {
    "total",
    "metropolitan adelaide",
    "metro adelaide",
    "grand total",
    "adelaide metropolitan",
    "suburb",
}


def _fetch_bytes(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=45) as resp:
        return resp.read()


def _parse_quarter_from_header(text: str) -> str | None:
    if not text:
        return None
    m = _PERIOD_HEADER_RE.search(str(text).replace("\n", " "))
    if not m:
        return None
    quarter, year = m.group(1), m.group(2)
    return f"{year}-Q{quarter}"


def _parse_quarter_from_resource_name(name: str) -> tuple[int, int] | None:
    m = _NAME_QUARTER_RE.search(name or "")
    if not m:
        return None
    return (int(m.group(2)), int(m.group(1)))


def _read_rows_from_file(path: Path) -> list[list]:
    """Read rows from either an XLSX or CSV Data.SA resource."""
    suffix = path.suffix.lower()
    if suffix == ".csv":
        text = path.read_text(encoding="utf-8", errors="replace")
        return list(csv.reader(io.StringIO(text)))

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb.active
    rows = [list(row) for row in ws.iter_rows(values_only=True)]
    wb.close()
    return rows


def parse_sa_table_rows(rows: list[list]) -> list[tuple[str, str, str, int, int | None]]:
    """Extract (suburb, lga, period, median_price, sales_count) from SA quarterly sheet rows."""
    header_idx = None
    for idx, row in enumerate(rows[:10]):
        joined = " ".join(str(c or "").lower() for c in row)
        if "suburb" in joined and "median" in joined:
            header_idx = idx
            break

    if header_idx is None:
        return []

    headers = [str(c or "").replace("\n", " ").strip() for c in rows[header_idx]]

    city_col = next((i for i, h in enumerate(headers) if "city" in h.lower() or "council" in h.lower()), 0)
    suburb_col = next((i for i, h in enumerate(headers) if "suburb" in h.lower()), 1)

    # Identify all (period, sales_col, median_col) pairs in the header
    sales_by_period: dict[str, int] = {}
    median_by_period: dict[str, int] = {}
    for idx, h in enumerate(headers):
        h_low = h.lower()
        if "change" in h_low:
            continue
        period = _parse_quarter_from_header(h)
        if not period:
            continue
        if "sales" in h_low:
            sales_by_period[period] = idx
        elif "median" in h_low:
            median_by_period[period] = idx

    period_specs = [
        (period, sales_by_period.get(period), med_col)
        for period, med_col in median_by_period.items()
    ]

    extracted: list[tuple[str, str, str, int, int | None]] = []
    for row in rows[header_idx + 1 :]:
        if len(row) <= suburb_col:
            continue
        raw_suburb = str(row[suburb_col] or "").strip()
        if not raw_suburb:
            continue
        if raw_suburb.lower() in _EXCLUDED_SUBURBS or raw_suburb.lower().startswith("source"):
            continue
        if raw_suburb.lower().startswith("note") or raw_suburb.lower().startswith("*"):
            continue

        suburb = normalize_suburb_name(raw_suburb)
        lga = normalize_suburb_name(str(row[city_col] or "")) if len(row) > city_col else ""

        for period, sales_col, med_col in period_specs:
            if len(row) <= med_col:
                continue
            price = parse_price(row[med_col])
            if price is None or price < MIN_VALID_PRICE or price > MAX_VALID_PRICE:
                continue
            sales = None
            if sales_col is not None and len(row) > sales_col:
                sales = parse_int(row[sales_col])
                if sales is not None and sales <= 0:
                    sales = None
            extracted.append((suburb, lga, period, price, sales))

    return extracted


def load_sa_records(
    refresh: bool = False,
    min_year: int = 2015,
) -> tuple[list[SuburbPriceRecord], dict]:
    """Fetch SA quarterly files from Data.SA CKAN API and build quarterly + derived annual series."""
    sa_dir = RAW_DIR / "sa"
    sa_dir.mkdir(parents=True, exist_ok=True)
    pkg_cache = sa_dir / "package.json"

    if refresh or not pkg_cache.exists():
        pkg_bytes = _fetch_bytes(SA_CKAN_PACKAGE_URL)
        pkg_cache.write_bytes(pkg_bytes)

    pkg = json.loads(pkg_cache.read_text(encoding="utf-8"))
    resources = pkg["result"]["resources"]

    # Sort resources oldest -> newest so newer revised figures overwrite prior estimates
    parsed_resources = []
    for res in resources:
        yq = _parse_quarter_from_resource_name(res.get("name", ""))
        if yq is None or yq[0] < min_year:
            continue
        parsed_resources.append((yq, res))
    parsed_resources.sort(key=lambda item: item[0])

    # Keyed by (suburb, period) -> (lga, median_price, sales_count)
    quarterly_map: dict[tuple[str, str], tuple[str, int, int | None]] = {}
    downloaded_files = 0
    failed_files: list[str] = []

    for (year, quarter), res in parsed_resources:
        url = res["url"]
        ext = ".csv" if url.lower().endswith(".csv") else ".xlsx"
        dest = sa_dir / f"sa_{year}_q{quarter}{ext}"

        if refresh or not dest.exists():
            try:
                dest.write_bytes(_fetch_bytes(url))
            except Exception as exc:
                failed_files.append(f"{res['name']}: {exc}")
                continue

        downloaded_files += 1
        try:
            rows = _read_rows_from_file(dest)
            entries = parse_sa_table_rows(rows)
            for suburb, lga, period, price, sales in entries:
                p_year = int(period.split("-Q")[0])
                if p_year < min_year:
                    continue
                quarterly_map[(suburb, period)] = (lga, price, sales)
        except Exception as exc:
            failed_files.append(f"{dest.name}: {exc}")

    records: list[SuburbPriceRecord] = []
    annual_buckets: dict[tuple[str, str], list[tuple[int, int, str]]] = defaultdict(list)

    for (suburb, period), (lga, price, sales) in quarterly_map.items():
        records.append(
            SuburbPriceRecord(
                state="SA",
                suburb=suburb,
                postcode="",
                lga=lga,
                property_type="house",
                granularity="quarterly",
                period=period,
                median_price=price,
                sales_count=sales,
                source="VGSA",
                is_derived=False,
            )
        )
        year_str = period.split("-Q")[0]
        weight = sales if (sales is not None and sales > 0) else 1
        annual_buckets[(suburb, year_str)].append((price, weight, lga))

    # Derive sales-weighted annual rollups for cross-state annual comparisons
    for (suburb, year_str), items in annual_buckets.items():
        total_weight = sum(w for _, w, _ in items)
        if len(items) < 2 and total_weight < 5:
            continue
        weighted_median = int(round(sum(p * w for p, w, _ in items) / total_weight))
        lga = next((lg for _, _, lg in items if lg), "")
        records.append(
            SuburbPriceRecord(
                state="SA",
                suburb=suburb,
                postcode="",
                lga=lga,
                property_type="house",
                granularity="annual",
                period=year_str,
                median_price=weighted_median,
                sales_count=total_weight,
                source="VGSA",
                is_derived=True,
            )
        )

    latest_quarter = max((p for _, p in quarterly_map.keys()), default="")
    info = {
        "files_processed": downloaded_files,
        "failed_files": failed_files,
        "latest_quarter": latest_quarter,
        "quarterly_records": len(quarterly_map),
        "aggregated_records": len(records),
    }
    return records, info
