"""NSW Valuer General Property Sales Information (PSI) ingestion & aggregation."""

from __future__ import annotations

import csv
import io
import statistics
import urllib.request
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from .config import (
    MAX_VALID_PRICE,
    MIN_VALID_PRICE,
    NSW_ARCHIVE_URL,
    NSW_MIN_SALES_ANNUAL,
    NSW_MIN_SALES_QUARTERLY,
    NSW_MIN_YEAR,
    RAW_DIR,
    USER_AGENT,
)
from .normalize import SuburbPriceRecord, normalize_suburb_name, parse_int, parse_price

_EXCLUDED_PURPOSES = {"commercial", "industrial", "rural", "car space"}


def download_nsw_archive(refresh: bool = False) -> Path:
    """Download the cleaned Valuer General NSW PSI archive ZIP if needed."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    dest = RAW_DIR / "nsw_archive.zip"
    if dest.exists() and not refresh:
        return dest

    req = urllib.request.Request(NSW_ARCHIVE_URL, headers={"User-Agent": USER_AGENT})
    tmp = dest.with_suffix(".zip.tmp")
    with urllib.request.urlopen(req, timeout=120) as resp, tmp.open("wb") as fh:
        while True:
            chunk = resp.read(1024 * 1024)
            if not chunk:
                break
            fh.write(chunk)
    tmp.replace(dest)
    return dest


def classify_nsw_property(row: dict[str, str]) -> str | None:
    """Classify a NSW PSI row into 'house', 'unit', 'land', or None (excluded)."""
    purpose = (row.get("Primary purpose (normalised)") or "").strip().lower()
    if purpose in _EXCLUDED_PURPOSES:
        return None

    nature = (row.get("Nature of property") or "").strip().upper()
    if nature == "R":
        has_strata = bool(
            (row.get("Strata lot number") or "").strip()
            or (row.get("Property unit number") or "").strip()
        )
        return "unit" if has_strata else "house"
    if nature == "V":
        return "land"
    return None


def parse_nsw_contract_period(contract_date: str) -> tuple[int, int] | None:
    """Parse YYYY-MM-DD into (year, quarter) if valid and >= NSW_MIN_YEAR."""
    if not contract_date or len(contract_date) < 7:
        return None
    try:
        year = int(contract_date[0:4])
        month = int(contract_date[5:7])
    except ValueError:
        return None
    if year < NSW_MIN_YEAR or year > 2030 or not (1 <= month <= 12):
        return None
    quarter = (month - 1) // 3 + 1
    return (year, quarter)


def load_nsw_records(refresh: bool = False) -> tuple[list[SuburbPriceRecord], dict]:
    """Ingest NSW settled property sales and aggregate to annual & quarterly suburb medians."""
    archive_path = download_nsw_archive(refresh=refresh)

    annual_prices: dict[tuple[str, str, str], list[int]] = defaultdict(list)
    quarterly_prices: dict[tuple[str, str, str], list[int]] = defaultdict(list)
    suburb_postcodes: dict[str, Counter[str]] = defaultdict(Counter)

    total_rows = 0
    kept_rows = 0
    csv_filename = ""

    with zipfile.ZipFile(archive_path) as zf:
        csv_names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
        if not csv_names:
            raise ValueError(f"No CSV found inside {archive_path}")
        csv_filename = csv_names[0]

        with zf.open(csv_filename) as raw_fh:
            reader = csv.DictReader(
                io.TextIOWrapper(raw_fh, encoding="utf-8", errors="replace")
            )
            for row in reader:
                total_rows += 1

                # Respect Valuer General quality flags & exclude multi-parcel bundle rows
                if row.get("Part interest flag") == "True":
                    continue
                if row.get("Non-market price flag") == "True":
                    continue
                if row.get("Date error flag") == "True":
                    continue
                parcels = parse_int(row.get("Parcels in sale"))
                if parcels is not None and parcels > 1:
                    continue

                prop_type = classify_nsw_property(row)
                if prop_type is None:
                    continue

                period_parts = parse_nsw_contract_period(row.get("Contract date", ""))
                if period_parts is None:
                    continue
                year, quarter = period_parts

                price = parse_price(row.get("Purchase price"))
                if price is None or price < MIN_VALID_PRICE or price > MAX_VALID_PRICE:
                    continue

                suburb = normalize_suburb_name(row.get("Property locality", ""))
                if not suburb:
                    continue

                postcode = (row.get("Property post code") or "").strip()
                if len(postcode) == 4 and postcode.isdigit():
                    suburb_postcodes[suburb][postcode] += 1

                annual_prices[(suburb, prop_type, str(year))].append(price)
                quarterly_prices[(suburb, prop_type, f"{year}-Q{quarter}")].append(price)
                kept_rows += 1

    primary_postcode = {
        suburb: counts.most_common(1)[0][0]
        for suburb, counts in suburb_postcodes.items()
        if counts
    }

    records: list[SuburbPriceRecord] = []

    for (suburb, prop_type, period), prices in annual_prices.items():
        if len(prices) < NSW_MIN_SALES_ANNUAL:
            continue
        records.append(
            SuburbPriceRecord(
                state="NSW",
                suburb=suburb,
                postcode=primary_postcode.get(suburb, ""),
                lga="",
                property_type=prop_type,
                granularity="annual",
                period=period,
                median_price=int(round(statistics.median(prices))),
                sales_count=len(prices),
                source="VGNSW",
                is_derived=False,
            )
        )

    for (suburb, prop_type, period), prices in quarterly_prices.items():
        if len(prices) < NSW_MIN_SALES_QUARTERLY:
            continue
        records.append(
            SuburbPriceRecord(
                state="NSW",
                suburb=suburb,
                postcode=primary_postcode.get(suburb, ""),
                lga="",
                property_type=prop_type,
                granularity="quarterly",
                period=period,
                median_price=int(round(statistics.median(prices))),
                sales_count=len(prices),
                source="VGNSW",
                is_derived=False,
            )
        )

    info = {
        "source_file": csv_filename,
        "raw_transactions": total_rows,
        "valid_residential_sales": kept_rows,
        "aggregated_records": len(records),
    }
    return records, info
