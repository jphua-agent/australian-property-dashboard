"""Unified ETL entrypoint: ingests NSW, VIC, and SA data into CSV + dashboard JSON."""

from __future__ import annotations

import argparse
import csv
import json
import statistics
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from .config import PROCESSED_DIR, SOURCE_METADATA
from .normalize import SuburbPriceRecord, period_sort_key
from .nsw import load_nsw_records
from .sa import load_sa_records
from .vic import load_vic_records


def _pct_change(current: int, previous: int | None) -> float | None:
    if previous is None or previous <= 0:
        return None
    return round(((current - previous) / previous) * 100.0, 2)


def _cagr(current: int, past: int | None, years: int) -> float | None:
    if past is None or past <= 0 or years <= 0:
        return None
    return round((((current / past) ** (1.0 / years)) - 1.0) * 100.0, 2)


def write_unified_csv(records: list[SuburbPriceRecord], dest: Path) -> None:
    """Write all normalized records to a tidy CSV file."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    sorted_records = sorted(
        records,
        key=lambda r: (
            r.state,
            r.suburb,
            r.property_type,
            r.granularity,
            period_sort_key(r.period),
        ),
    )

    fieldnames = [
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
    with dest.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for r in sorted_records:
            writer.writerow(
                {
                    "state": r.state,
                    "suburb": r.suburb,
                    "postcode": r.postcode,
                    "lga": r.lga,
                    "property_type": r.property_type,
                    "granularity": r.granularity,
                    "period": r.period,
                    "median_price": r.median_price,
                    "sales_count": "" if r.sales_count is None else r.sales_count,
                    "source": r.source,
                    "is_derived": str(r.is_derived).lower(),
                }
            )


def build_dashboard_payload(
    records: list[SuburbPriceRecord],
    state_info: dict,
) -> dict:
    """Build a compact, pre-indexed JSON dataset optimized for the web dashboard."""
    # Group series by (state, suburb, property_type, granularity)
    grouped: dict[tuple[str, str, str, str], list[SuburbPriceRecord]] = defaultdict(list)
    for r in records:
        grouped[(r.state, r.suburb, r.property_type, r.granularity)].append(r)

    # Also build state-level benchmark medians per (state, property_type, granularity, period)
    state_period_prices: dict[tuple[str, str, str, str], list[int]] = defaultdict(list)
    for r in records:
        state_period_prices[(r.state, r.property_type, r.granularity, r.period)].append(
            r.median_price
        )

    state_benchmarks: dict[str, dict] = {}
    for (state, prop_type, gran, period), prices in state_period_prices.items():
        st_node = state_benchmarks.setdefault(state, {})
        pt_node = st_node.setdefault(prop_type, {})
        gr_node = pt_node.setdefault(gran, [])
        gr_node.append(
            {
                "p": period,
                "m": int(round(statistics.median(prices))),
                "n": len(prices),
            }
        )

    for st_node in state_benchmarks.values():
        for pt_node in st_node.values():
            for gran, series in pt_node.items():
                series.sort(key=lambda x: period_sort_key(x["p"]))

    # Build suburb series entries with precomputed KPIs
    suburbs_index: list[dict] = []
    for (state, suburb, prop_type, gran), recs in grouped.items():
        recs.sort(key=lambda r: period_sort_key(r.period))
        postcode = next((r.postcode for r in recs if r.postcode), "")
        lga = next((r.lga for r in recs if r.lga), "")
        is_derived = any(r.is_derived for r in recs)

        # Pick the most complete latest period for KPIs:
        # For NSW annual 2026 (partial year) or SA annual 2026 (3 quarters), still display latest
        # but compute YoY against exact prior year (or 4 quarters prior for quarterly)
        period_map = {r.period: r for r in recs}
        latest = recs[-1]

        yoy = None
        cagr_5y = None
        if gran == "annual":
            latest_yr = int(latest.period)
            prev_rec = period_map.get(str(latest_yr - 1))
            yoy = _pct_change(latest.median_price, prev_rec.median_price if prev_rec else None)
            rec_5y = period_map.get(str(latest_yr - 5))
            if rec_5y:
                cagr_5y = _cagr(latest.median_price, rec_5y.median_price, 5)
            else:
                # Fallback to 3-year CAGR if 5-year not available
                rec_3y = period_map.get(str(latest_yr - 3))
                if rec_3y:
                    cagr_5y = _cagr(latest.median_price, rec_3y.median_price, 3)
        else:
            yr, q = latest.period.split("-Q")
            prev_rec = period_map.get(f"{int(yr) - 1}-Q{q}")
            yoy = _pct_change(latest.median_price, prev_rec.median_price if prev_rec else None)
            rec_5y = period_map.get(f"{int(yr) - 5}-Q{q}")
            if rec_5y:
                cagr_5y = _cagr(latest.median_price, rec_5y.median_price, 5)

        # Compact series arrays: [period, median_price, sales_count]
        series = [
            [r.period, r.median_price, r.sales_count]
            for r in recs
        ]

        suburbs_index.append(
            {
                "st": state,
                "s": suburb,
                "pc": postcode,
                "lga": lga,
                "t": prop_type,
                "g": gran,
                "lp": latest.period,
                "lm": latest.median_price,
                "ls": latest.sales_count,
                "yoy": yoy,
                "cagr": cagr_5y,
                "drv": is_derived,
                "pts": series,
            }
        )

    suburbs_index.sort(key=lambda x: (x["st"], x["s"], x["t"], x["g"]))

    unique_suburbs_by_state: dict[str, set[str]] = defaultdict(set)
    for item in suburbs_index:
        unique_suburbs_by_state[item["st"]].add(item["s"])

    summary = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total_records": len(records),
        "total_series": len(suburbs_index),
        "unique_suburbs": {st: len(subs) for st, subs in sorted(unique_suburbs_by_state.items())},
        "sources": SOURCE_METADATA,
        "ingestion_stats": state_info,
    }

    return {
        "meta": summary,
        "benchmarks": state_benchmarks,
        "series": suburbs_index,
    }


def run_pipeline(states: list[str], refresh: bool = False) -> dict:
    """Execute the ETL pipeline for the requested states."""
    all_records: list[SuburbPriceRecord] = []
    state_info: dict = {}

    if "NSW" in states:
        print("[NSW] Loading Valuer General NSW sales...")
        nsw_recs, nsw_meta = load_nsw_records(refresh=refresh)
        all_records.extend(nsw_recs)
        state_info["NSW"] = nsw_meta
        print(
            f"[NSW] Done: {nsw_meta['valid_residential_sales']:,} valid sales -> "
            f"{nsw_meta['aggregated_records']:,} suburb-period records"
        )

    if "VIC" in states:
        print("[VIC] Loading Valuer-General Victoria medians...")
        vic_recs, vic_meta = load_vic_records(refresh=refresh)
        all_records.extend(vic_recs)
        state_info["VIC"] = vic_meta
        print(f"[VIC] Done: {vic_meta['aggregated_records']:,} suburb-period records")

    if "SA" in states:
        print("[SA] Loading South Australia Data.SA quarterly house sales...")
        sa_recs, sa_meta = load_sa_records(refresh=refresh)
        all_records.extend(sa_recs)
        state_info["SA"] = sa_meta
        print(
            f"[SA] Done: {sa_meta['files_processed']} quarterly files -> "
            f"{sa_meta['aggregated_records']:,} suburb-period records (latest: {sa_meta['latest_quarter']})"
        )

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = PROCESSED_DIR / "suburb_prices.csv"
    json_path = PROCESSED_DIR / "dashboard_data.json"
    meta_path = PROCESSED_DIR / "metadata.json"

    write_unified_csv(all_records, csv_path)
    payload = build_dashboard_payload(all_records, state_info)

    with json_path.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, separators=(",", ":"))

    with meta_path.open("w", encoding="utf-8") as fh:
        json.dump(payload["meta"], fh, indent=2)

    print(
        f"\n[DONE] Wrote:\n"
        f"  - {csv_path} ({csv_path.stat().st_size / 1_048_576:.2f} MB)\n"
        f"  - {json_path} ({json_path.stat().st_size / 1_048_576:.2f} MB)\n"
        f"  - {meta_path}"
    )
    return payload["meta"]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Ingest free Australian government property sales data (NSW, VIC, SA)."
    )
    parser.add_argument(
        "--states",
        nargs="+",
        default=["NSW", "VIC", "SA"],
        choices=["NSW", "VIC", "SA"],
        help="States to ingest (default: NSW VIC SA)",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Re-download raw source files even if cached locally",
    )
    args = parser.parse_args()
    run_pipeline(states=args.states, refresh=args.refresh)


if __name__ == "__main__":
    main()
