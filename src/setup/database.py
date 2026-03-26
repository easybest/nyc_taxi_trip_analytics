import duckdb
from rich.console import Console
from rich.table import Table
from rich import box

from src.config import DB_PATH
from src.db import get_connection

_TRIP_TABLES = ["yellow_trips", "green_trips", "fhv_trips", "hvfhv_trips"]
_ALL_TABLES  = _TRIP_TABLES + ["taxi_zones", "import_log"]
_ALL_VIEWS   = ["trips", "cleaned_trips"]

# ── DDL ───────────────────────────────────────────────────────────────────────

_CREATE_YELLOW = """
CREATE TABLE IF NOT EXISTS yellow_trips (
    vendor_id             TINYINT,
    pickup_datetime       TIMESTAMP,
    dropoff_datetime      TIMESTAMP,
    passenger_count       TINYINT,
    trip_distance         DOUBLE,
    ratecode_id           TINYINT,
    store_and_fwd_flag    VARCHAR(1),
    pu_location_id        SMALLINT,
    do_location_id        SMALLINT,
    payment_type          TINYINT,
    fare_amount           DOUBLE,
    extra                 DOUBLE,
    mta_tax               DOUBLE,
    tip_amount            DOUBLE,
    tolls_amount          DOUBLE,
    improvement_surcharge DOUBLE,
    total_amount          DOUBLE,
    congestion_surcharge  DOUBLE,
    airport_fee           DOUBLE,
    source_file           VARCHAR,
    source_year           SMALLINT,
    source_month          TINYINT,
    is_invalid            BOOLEAN DEFAULT FALSE,
    invalid_reason        VARCHAR
)
"""

_CREATE_GREEN = """
CREATE TABLE IF NOT EXISTS green_trips (
    vendor_id             TINYINT,
    pickup_datetime       TIMESTAMP,
    dropoff_datetime      TIMESTAMP,
    store_and_fwd_flag    VARCHAR(1),
    ratecode_id           TINYINT,
    pu_location_id        SMALLINT,
    do_location_id        SMALLINT,
    passenger_count       TINYINT,
    trip_distance         DOUBLE,
    fare_amount           DOUBLE,
    extra                 DOUBLE,
    mta_tax               DOUBLE,
    tip_amount            DOUBLE,
    tolls_amount          DOUBLE,
    ehail_fee             DOUBLE,
    improvement_surcharge DOUBLE,
    total_amount          DOUBLE,
    payment_type          TINYINT,
    trip_type             TINYINT,
    congestion_surcharge  DOUBLE,
    source_file           VARCHAR,
    source_year           SMALLINT,
    source_month          TINYINT,
    is_invalid            BOOLEAN DEFAULT FALSE,
    invalid_reason        VARCHAR
)
"""

_CREATE_FHV = """
CREATE TABLE IF NOT EXISTS fhv_trips (
    dispatching_base_num  VARCHAR(10),
    pickup_datetime       TIMESTAMP,
    dropoff_datetime      TIMESTAMP,
    pu_location_id        SMALLINT,
    do_location_id        SMALLINT,
    shared_ride_flag      TINYINT,
    affiliated_base_num   VARCHAR(10),
    source_file           VARCHAR,
    source_year           SMALLINT,
    source_month          TINYINT,
    is_invalid            BOOLEAN DEFAULT FALSE,
    invalid_reason        VARCHAR
)
"""

_CREATE_HVFHV = """
CREATE TABLE IF NOT EXISTS hvfhv_trips (
    license_num           VARCHAR(20),
    dispatching_base_num  VARCHAR(10),
    originating_base_num  VARCHAR(10),
    request_datetime      TIMESTAMP,
    on_scene_datetime     TIMESTAMP,
    pickup_datetime       TIMESTAMP,
    dropoff_datetime      TIMESTAMP,
    pu_location_id        SMALLINT,
    do_location_id        SMALLINT,
    trip_miles            DOUBLE,
    trip_time             INTEGER,
    base_passenger_fare   DOUBLE,
    tolls                 DOUBLE,
    bcf                   DOUBLE,
    sales_tax             DOUBLE,
    congestion_surcharge  DOUBLE,
    airport_fee           DOUBLE,
    tips                  DOUBLE,
    driver_pay            DOUBLE,
    shared_request_flag   BOOLEAN,
    shared_match_flag     BOOLEAN,
    access_a_ride_flag    BOOLEAN,
    wav_request_flag      BOOLEAN,
    wav_match_flag        BOOLEAN,
    source_file           VARCHAR,
    source_year           SMALLINT,
    source_month          TINYINT,
    is_invalid            BOOLEAN DEFAULT FALSE,
    invalid_reason        VARCHAR
)
"""

_CREATE_ZONES = """
CREATE TABLE IF NOT EXISTS taxi_zones (
    location_id  SMALLINT PRIMARY KEY,
    borough      VARCHAR(50),
    zone         VARCHAR(100),
    service_zone VARCHAR(50)
)
"""

_CREATE_IMPORT_LOG = """
CREATE TABLE IF NOT EXISTS import_log (
    filename     VARCHAR(100) PRIMARY KEY,
    vehicle_type VARCHAR(10),
    year         SMALLINT,
    month        TINYINT,
    row_count    INTEGER,
    file_size_mb DOUBLE,
    imported_at  TIMESTAMP DEFAULT current_timestamp
)
"""


_CREATE_VIEW_TRIPS = """
CREATE OR REPLACE VIEW trips AS
SELECT
    'yellow'                  AS vehicle_type,
    pickup_datetime,
    dropoff_datetime,
    pu_location_id,
    do_location_id,
    trip_distance,
    fare_amount,
    tip_amount,
    total_amount,
    CAST(passenger_count AS TINYINT) AS passenger_count,
    payment_type,
    source_file,
    source_year,
    source_month,
    is_invalid,
    invalid_reason
FROM yellow_trips
UNION ALL
SELECT
    'green',
    pickup_datetime,
    dropoff_datetime,
    pu_location_id,
    do_location_id,
    trip_distance,
    fare_amount,
    tip_amount,
    total_amount,
    CAST(passenger_count AS TINYINT),
    payment_type,
    source_file,
    source_year,
    source_month,
    is_invalid,
    invalid_reason
FROM green_trips
UNION ALL
SELECT
    'fhv',
    pickup_datetime,
    dropoff_datetime,
    pu_location_id,
    do_location_id,
    NULL::DOUBLE  AS trip_distance,
    NULL::DOUBLE  AS fare_amount,
    NULL::DOUBLE  AS tip_amount,
    NULL::DOUBLE  AS total_amount,
    NULL::TINYINT AS passenger_count,
    NULL::TINYINT AS payment_type,
    source_file,
    source_year,
    source_month,
    is_invalid,
    invalid_reason
FROM fhv_trips
UNION ALL
SELECT
    'hvfhv',
    pickup_datetime,
    dropoff_datetime,
    pu_location_id,
    do_location_id,
    trip_miles                                                AS trip_distance,
    base_passenger_fare                                       AS fare_amount,
    tips                                                      AS tip_amount,
    COALESCE(base_passenger_fare, 0)
        + COALESCE(tolls, 0)
        + COALESCE(bcf, 0)
        + COALESCE(sales_tax, 0)
        + COALESCE(congestion_surcharge, 0)
        + COALESCE(airport_fee, 0)
        + COALESCE(tips, 0)                                   AS total_amount,
    NULL::TINYINT AS passenger_count,
    NULL::TINYINT AS payment_type,
    source_file,
    source_year,
    source_month,
    is_invalid,
    invalid_reason
FROM hvfhv_trips
"""

_CREATE_VIEW_CLEANED = """
CREATE OR REPLACE VIEW cleaned_trips AS
SELECT * FROM trips WHERE is_invalid = FALSE
"""

# ── Public API ────────────────────────────────────────────────────────────────

def test_connection(console: Console) -> None:
    """Test DuckDB connection and show DB file info."""
    try:
        conn = get_connection()
        ver  = conn.execute("SELECT version()").fetchone()[0]
        conn.close()
        size = f"{DB_PATH.stat().st_size / 1e6:.1f} MB" if DB_PATH.exists() else "not created yet"
        console.print(f"  [green]✓ Connected[/green]  DuckDB {ver}")
        console.print(f"  [dim]Path:[/dim] {DB_PATH}  ({size})")
    except Exception as e:
        console.print(f"  [red]✗ Connection failed:[/red] {e}")


def init(console: Console) -> None:
    """Create all tables and views. Safe to run multiple times (IF NOT EXISTS)."""
    conn = get_connection()
    steps = [
        ("yellow_trips",         _CREATE_YELLOW),
        ("green_trips",          _CREATE_GREEN),
        ("fhv_trips",            _CREATE_FHV),
        ("hvfhv_trips",          _CREATE_HVFHV),
        ("taxi_zones",           _CREATE_ZONES),
        ("import_log",           _CREATE_IMPORT_LOG),
        ("trips (view)",         _CREATE_VIEW_TRIPS),
        ("cleaned_trips (view)", _CREATE_VIEW_CLEANED),
    ]
    for name, ddl in steps:
        conn.execute(ddl)
        console.print(f"  [green]✓[/green] {name}")

    conn.close()
    console.print(f"\n[bold green]Database ready:[/bold green] {DB_PATH}")


def list_tables(console: Console) -> None:
    """List all tables and views with row counts."""
    if not DB_PATH.exists():
        console.print("[yellow]Database not initialized.[/yellow]")
        return
    conn = get_connection()
    tbl  = Table(box=box.SIMPLE, header_style="bold")
    tbl.add_column("Name",  style="cyan")
    tbl.add_column("Type",  style="dim")
    tbl.add_column("Rows",  justify="right")

    for name in _ALL_TABLES:
        try:
            n = conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
            tbl.add_row(name, "table", f"{n:,}")
        except Exception:
            tbl.add_row(name, "table", "[dim]not found[/dim]")

    for name in _ALL_VIEWS:
        try:
            n = conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
            tbl.add_row(name, "view", f"{n:,}")
        except Exception:
            tbl.add_row(name, "view", "[dim]not found[/dim]")

    conn.close()
    console.print(tbl)
    size = f"{DB_PATH.stat().st_size / 1e6:.1f} MB"
    console.print(f"  [dim]Database file: {DB_PATH}  ({size})[/dim]")


def truncate_all(console: Console) -> None:
    """Delete all rows from trip tables and reset import_log."""
    conn = get_connection()
    for table in _TRIP_TABLES + ["import_log"]:
        try:
            conn.execute(f"DELETE FROM {table}")
            console.print(f"  [green]✓[/green] Truncated {table}")
        except Exception as e:
            console.print(f"  [red]✗[/red] {table}: {e}")
    conn.close()


def drop_all(console: Console) -> None:
    """Drop all views and tables."""
    conn = get_connection()
    for name in _ALL_VIEWS:
        try:
            conn.execute(f"DROP VIEW IF EXISTS {name}")
            console.print(f"  [green]✓[/green] Dropped view {name}")
        except Exception as e:
            console.print(f"  [red]✗[/red] {name}: {e}")
    for name in _ALL_TABLES:
        try:
            conn.execute(f"DROP TABLE IF EXISTS {name}")
            console.print(f"  [green]✓[/green] Dropped table {name}")
        except Exception as e:
            console.print(f"  [red]✗[/red] {name}: {e}")
    conn.close()
