# Australian Property Dashboard (Free Government Data: NSW, VIC & SA)

Track Australian residential sale prices by suburb using **100% free, open government Valuer-General data** across **New South Wales**, **Victoria**, and **South Australia**.

- **Live Dashboard (GitHub Pages):** https://jphua-agent.github.io/australian-property-dashboard/
- **Automated Updates:** Refreshed weekly via [`.github/workflows/refresh-and-deploy.yml`](.github/workflows/refresh-and-deploy.yml) (and on-demand via `workflow_dispatch`).

## Data Sources & Attribution

| State | Authority | Coverage | Granularity | Access Method | Licence |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **NSW** | Valuation NSW (Valuer General NSW) | All NSW suburbs — houses, units & vacant land (2019–2026) | Individual settled sales aggregated to **Annual & Quarterly** medians | Cleaned CSV archive via [nswpropertysalesdata.com](https://nswpropertysalesdata.com/) | Creative Commons Attribution (Valuation NSW) |
| **VIC** | Valuer-General Victoria (Dept. of Transport and Planning) | All Victorian suburbs & towns — houses, units & vacant land (2015–2025) | **Annual** suburb medians | [publicdata.au](https://publicdata.au/d/vic-median-house-prices-by-suburb/) CC BY 4.0 mirror of DataVic | CC BY 4.0 (State of Victoria) |
| **SA** | SA Office of the Valuer-General (DHUD) | Metropolitan Adelaide suburbs — houses (2015–2026) | **Quarterly** medians & sales counts (+ derived weighted annual rollups) | Direct [Data.SA CKAN API](https://data.sa.gov.au/data/dataset/metro-median-house-sales) | CC BY 4.0 (Government of South Australia) |

> **Methodology Notes:**
> - **NSW** filters out part-interest transfers, non-market prices, date errors, and multi-parcel bundle sales, and requires at least 3 sales/year (or 2/quarter) per suburb-type. Strata/unit records are separated from freestanding houses using strata lot and unit numbers.
> - **VIC** reports official Valuer-General Victoria annual suburb medians (no sales counts published in the time-series file).
> - **SA** publishes official quarterly median house prices for Metropolitan Adelaide; annual figures in cross-state views are sales-weighted averages of quarterly medians (flagged `is_derived = true`).

## Project Structure

```text
├── pipeline/          # Modular ETL pipeline (NSW, VIC, SA -> unified schema)
│   ├── config.py      # Source URLs, thresholds, and licence metadata
│   ├── normalize.py   # Suburb name normalization & unified record schema
│   ├── nsw.py         # NSW Valuer General PSI downloader & aggregator
│   ├── vic.py         # VIC Valuer-General CSV ingester
│   ├── sa.py          # SA Data.SA CKAN API ingester
│   └── run.py         # CLI entrypoint
├── data/processed/    # Generated unified CSV, dashboard JSON, and metadata
├── web/               # Interactive HTML/CSS/JS dashboard (zero build step)
└── tests/             # Unit and processed-data integrity tests
```

## Quick Start

### 1. Set up Python environment & run the ETL

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Ingest all three states (uses cached raw files unless --refresh is passed)
python -m pipeline.run

# Force re-download of latest upstream releases
python -m pipeline.run --refresh
```

This generates:
- `data/processed/suburb_prices.csv` — tidy flat CSV for Excel, Python, R, or BI tools
- `data/processed/dashboard_data.json` — compact indexed dataset powering the web dashboard
- `data/processed/metadata.json` — ingestion stats, refresh timestamp, and licences

### 2. Launch the Interactive Dashboard

Serve the repository root with any static HTTP server:

```bash
python3 -m http.server 8080
```

Then open `http://localhost:8080/web/` in your browser.

### 3. Run Tests

```bash
pytest
```
