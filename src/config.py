from pathlib import Path

ROOT        = Path(__file__).parent.parent
DATA_DIR    = ROOT / "data"
RAW_DIR     = DATA_DIR / "raw"
DB_PATH     = DATA_DIR / "taxi.duckdb"
FIGURES_DIR = ROOT / "report" / "figures"

VEHICLE_TYPES = ["yellow", "green", "fhv", "hvfhv"]

# TLC parquet filename prefix per type
FILE_PREFIX = {
    "yellow": "yellow_tripdata",
    "green":  "green_tripdata",
    "fhv":    "fhv_tripdata",
    "hvfhv":  "fhvhv_tripdata",   # TLC uses fhvhv in filename
}

# Download target ranges (year, month) inclusive
DOWNLOAD_RANGE = {
    "yellow": ((2022, 12), (2025, 11)),
    "green":  ((2022, 12), (2025, 11)),
    "fhv":    ((2023,  1), (2025, 12)),
    "hvfhv":  ((2023,  1), (2025, 12)),
}

# TLC historical availability (for status display)
TLC_AVAILABLE_FROM = {
    "yellow": "2009-01",
    "green":  "2013-08",
    "fhv":    "2015-01",
    "hvfhv":  "2019-02",
}
TLC_AVAILABLE_TO = {
    "yellow": "2025-11",
    "green":  "2025-11",
    "fhv":    "2025-12",
    "hvfhv":  "2026-01",
}

VEHICLE_LABELS = {
    "yellow": "Yellow Taxi",
    "green":  "Green Taxi",
    "fhv":    "For-Hire Vehicle",
    "hvfhv":  "High Volume FHV",
}

BASE_URL  = "https://d37ci6vzurychx.cloudfront.net/trip-data"
ZONES_CSV = "https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv"
ZONES_SHP = "https://d37ci6vzurychx.cloudfront.net/misc/taxi_zones.zip"


def month_range(start: tuple[int, int], end: tuple[int, int]) -> list[tuple[int, int]]:
    """Return list of (year, month) tuples from start to end inclusive."""
    result = []
    y, m = start
    ey, em = end
    while (y, m) <= (ey, em):
        result.append((y, m))
        m += 1
        if m > 12:
            m = 1
            y += 1
    return result


def parquet_filename(vtype: str, year: int, month: int) -> str:
    return f"{FILE_PREFIX[vtype]}_{year}-{month:02d}.parquet"


def parquet_path(vtype: str, year: int, month: int) -> Path:
    return RAW_DIR / vtype / parquet_filename(vtype, year, month)
