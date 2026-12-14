"""Victoria Valuer-General (Victorian Property Sales Report) ingestion via publicdata.au."""

from __future__ import annotations

import csv
import json
import urllib.request
from pathlib import Path

from .config import MAX_VALID_PRICE, MIN_VALID_PRICE, RAW_DIR, USER_AGENT, VIC_DATASETS
from .normalize import SuburbPriceRecord, normalize_suburb_name, parse_int, parse_price


def _fetch_bytes(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


def download_vic_csv(prop_type: str, refresh: bool = False) -> tuple[Path, str]:
    """Download the latest VIC median prices CSV and return (path, version)."""
    vic_dir = RAW_DIR / "vic"
    vic_dir.mkdir(parents=True, exist_ok=True)
    csv_path = vic_dir / f"vic_{prop_type}.csv"
    ver_path = vic_dir / f"vic_{prop_type}_version.json"

    cfg = VIC_DATASETS[prop_type]
    version = "unknown"

    if refresh or not ver_path.exists():
        try:
            ver_bytes = _fetch_bytes(cfg["versions_url"])
            ver_path.write_bytes(ver_bytes)
        except Exception:
            pass

    if ver_path.exists():
        try:
            meta = json.loads(ver_path.read_text(encoding="utf-8"))
            version = str(meta.get("latest", "unknown"))
        except Exception:
            pass

    if refresh or not csv_path.exists():
        data = _fetch_bytes(cfg["csv_url"])
        csv_path.write_bytes(data)

    return csv_path, version


def load_vic_records(refresh: bool = False) -> tuple[list[SuburbPriceRecord], dict]:
    """Load Valuer-General Victoria annual suburb medians for houses, units, and land."""
    records: list[SuburbPriceRecord] = []
    versions: dict[str, str] = {}
    counts_by_type: dict[str, int] = {}

    for prop_type in ("house", "unit", "land"):
        csv_path, version = download_vic_csv(prop_type, refresh=refresh)
        versions[prop_type] = version
        type_count = 0

        with csv_path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                suburb = normalize_suburb_name(row.get("locality", ""))
                year = parse_int(row.get("year"))
                price = parse_price(row.get("median_price"))

                if not suburb or year is None or price is None:
                    continue
                if price < MIN_VALID_PRICE or price > MAX_VALID_PRICE:
                    continue

                records.append(
                    SuburbPriceRecord(
                        state="VIC",
                        suburb=suburb,
                        postcode="",
                        lga="",
                        property_type=prop_type,
                        granularity="annual",
                        period=str(year),
                        median_price=price,
                        sales_count=None,
                        source="VGV",
                        is_derived=False,
                    )
                )
                type_count += 1

        counts_by_type[prop_type] = type_count

    info = {
        "versions": versions,
        "records_by_type": counts_by_type,
        "aggregated_records": len(records),
    }
    return records, info
