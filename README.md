# NYC Taxi Trip Analytics

A comprehensive analysis of transportation patterns in New York City, built on [NYC TLC Trip Record Data](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page). This project covers data acquisition, cleaning, and multi-dimensional analysis of urban mobility patterns, seasonal trends, and fare drivers.

## Overview

The project provides an interactive CLI that walks you through the full pipeline — from downloading raw data to producing analytical charts:

- **Data Acquisition** — Automatically download TLC Parquet trip records (2022-12 to 2025-12)
- **Storage** — DuckDB as the analytical database, handling hundreds of millions of rows
- **Data Cleaning** — Rule-based engine that flags invalid records (datetime anomalies, excessive speed, fare outliers, etc.)
- **Analysis** — Descriptive statistics, temporal patterns, spatial distribution, fare regression, and more

### Vehicle Types Covered

| Type | Description | Date Range |
|------|-------------|------------|
| Yellow Taxi | Medallion taxis | 2022-12 – 2025-11 |
| Green Taxi | Street-hail livery | 2022-12 – 2025-11 |
| FHV | For-Hire Vehicles | 2023-01 – 2025-12 |
| HVFHV | High Volume FHV (Uber, Lyft, etc.) | 2023-01 – 2025-12 |

## Requirements

- Python >= 3.12
- [uv](https://docs.astral.sh/uv/) (recommended Python package manager)

## Getting Started

### 1. Clone and install dependencies

```bash
git clone <repo-url>
cd nyc_taxi_trip_analytics
uv sync
```

### 2. Launch the program

```bash
uv run python main.py
```

This opens an interactive menu:

```
╭─────── NYC Taxi Trip Analytics ───────╮
│  1  Initial Setup                     │
│  2  Data Analysis                     │
│  0  Exit                              │
╰───────────────────────────────────────╯
```

### 3. Initial Setup (first-time use)

Go to `1 → Initial Setup` and follow these steps in order:

**Step 1: Initialize the database**

`1 → Database → 2 → Initialize Tables`

Creates the DuckDB database file (`data/taxi.duckdb`) with all tables and views.

**Step 2: Download data**

`2 → Download Data → 2 → Download by vehicle type → 5 → All types`

Downloads Parquet files from the TLC CDN into `data/raw/`. Already-downloaded files are automatically skipped.

> **Note:** The full dataset is **tens of GB**. You can download by vehicle type or by year to manage disk space and download time.

**Step 3: Import data**

`3 → Import Data → 2 → Import all downloaded files`

Loads Parquet files into DuckDB. An `import_log` table tracks what has been imported — re-runs skip already-imported files.

**Step 4: Clean data**

`4 → Data Cleaning → 2 → Run cleaning`

Flags invalid records (`is_invalid = TRUE`) without deleting original data. Cleaning rules include:

- Null or reversed timestamps, pickup outside source file month
- Location IDs outside NYC range (1–263)
- Negative/zero/excessive fares
- Zero-distance trips, duration < 1 min or > 24 hours, distance > 200 miles, speed > 100 mph

### 4. Run Analysis

From the main menu, select `2 → Data Analysis`:

| Module | Description |
|--------|-------------|
| Dataset Overview | High-level summary of the dataset |
| Descriptive Statistics | Core trip metrics, fare & distance distributions |
| Temporal Analysis | Hourly / day-of-week / monthly / seasonal patterns, peak vs off-peak, year-over-year |
| Spatial Analysis | Borough distribution, top pickup/drop-off zones, density maps, OD pairs, supply-demand imbalance |
| Fare & Distance Analysis | Speed distribution, fare-distance regression, multivariate OLS fare determinants, tip analysis |

Select `6 → Run All & Export All Figures` to run every analysis module and save all charts to `report/figures/`.

## Project Structure

```
nyc_taxi_trip_analytics/
├── main.py                  # Entry point
├── pyproject.toml           # Project config & dependencies
├── src/
│   ├── cli.py               # Interactive menu system
│   ├── config.py            # Constants (URLs, paths, date ranges)
│   ├── db.py                # DuckDB connection helpers
│   ├── setup/
│   │   ├── database.py      # DDL — table & view creation
│   │   ├── download.py      # Data downloader with progress bars
│   │   ├── import_data.py   # Parquet-to-DuckDB importer
│   │   └── cleaning.py      # Rule-based cleaning engine
│   └── analysis/
│       ├── overview.py      # Dataset overview
│       ├── descriptive.py   # Descriptive statistics
│       ├── temporal.py      # Temporal pattern analysis
│       ├── spatial.py       # Spatial distribution analysis
│       ├── fare.py          # Fare & distance analysis
│       └── colors.py        # Chart color schemes
├── data/
│   ├── raw/                 # Downloaded Parquet files (gitignored)
│   └── taxi.duckdb          # DuckDB database file (gitignored)
├── report/
│   └── figures/             # Exported analysis charts
└── docs/
    └── references/          # TLC data dictionaries, taxi zone shapefiles
```

## Key Dependencies

| Package | Purpose |
|---------|---------|
| duckdb | Embedded analytical database |
| rich | Terminal UI (menus, progress bars, tables) |
| matplotlib / seaborn | Data visualization |
| geopandas | Geospatial analysis & choropleth maps |
| pandas / numpy | Data manipulation |
| requests | HTTP downloads |

## Data Source

[NYC Taxi & Limousine Commission (TLC) Trip Record Data](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page)

Data dictionaries and reference documents are available in `docs/references/`.
