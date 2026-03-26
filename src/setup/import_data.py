from pathlib import Path
from rich.console import Console
from rich.table import Table
from rich import box

from src.config import (
    VEHICLE_TYPES, VEHICLE_LABELS, DOWNLOAD_RANGE, DB_PATH,
    month_range, parquet_filename, parquet_path,
)
from src.db import get_connection, parquet_has_column

# ── Column SELECT builders ────────────────────────────────────────────────────

def _yellow_select(conn, path: str, fname: str, year: int, month: int) -> str:
    airport = "airport_fee" if parquet_has_column(conn, path, "airport_fee") else "0.0"
    return f"""
        VendorID,
        tpep_pickup_datetime,
        tpep_dropoff_datetime,
        passenger_count,
        trip_distance,
        RatecodeID,
        store_and_fwd_flag,
        PULocationID,
        DOLocationID,
        payment_type,
        fare_amount,
        extra,
        mta_tax,
        tip_amount,
        tolls_amount,
        improvement_surcharge,
        total_amount,
        congestion_surcharge,
        COALESCE(CAST({airport} AS DOUBLE), 0.0),
        '{fname}', CAST({year} AS SMALLINT), CAST({month} AS TINYINT), FALSE, NULL
    """


def _green_select(conn, path: str, fname: str, year: int, month: int) -> str:
    ehail = "ehail_fee" if parquet_has_column(conn, path, "ehail_fee") else "0.0"
    return f"""
        VendorID,
        lpep_pickup_datetime,
        lpep_dropoff_datetime,
        store_and_fwd_flag,
        RatecodeID,
        PULocationID,
        DOLocationID,
        passenger_count,
        trip_distance,
        fare_amount,
        extra,
        mta_tax,
        tip_amount,
        tolls_amount,
        COALESCE(CAST({ehail} AS DOUBLE), 0.0),
        improvement_surcharge,
        total_amount,
        payment_type,
        trip_type,
        congestion_surcharge,
        '{fname}', CAST({year} AS SMALLINT), CAST({month} AS TINYINT), FALSE, NULL
    """


def _fhv_select(conn, path: str, fname: str, year: int, month: int) -> str:
    # Column names vary across years
    pu = "PUlocationID" if parquet_has_column(conn, path, "PUlocationID") else "PULocationID"
    do = "DOlocationID" if parquet_has_column(conn, path, "DOlocationID") else "DOLocationID"
    dropoff = "dropOff_datetime" if parquet_has_column(conn, path, "dropOff_datetime") else "dropoff_datetime"
    aff = (
        "Affiliated_base_number"
        if parquet_has_column(conn, path, "Affiliated_base_number")
        else "NULL"
    )
    return f"""
        dispatching_base_num,
        pickup_datetime,
        {dropoff},
        TRY_CAST({pu} AS SMALLINT),
        TRY_CAST({do} AS SMALLINT),
        TRY_CAST(SR_Flag AS TINYINT),
        CAST({aff} AS VARCHAR),
        '{fname}', CAST({year} AS SMALLINT), CAST({month} AS TINYINT), FALSE, NULL
    """


def _hvfhv_select(conn, path: str, fname: str, year: int, month: int) -> str:
    orig = (
        "originating_base_num"
        if parquet_has_column(conn, path, "originating_base_num")
        else "NULL"
    )
    on_scene = (
        "on_scene_datetime"
        if parquet_has_column(conn, path, "on_scene_datetime")
        else "NULL::TIMESTAMP"
    )

    def bool_col(col: str) -> str:
        if parquet_has_column(conn, path, col):
            return f"CASE WHEN UPPER(CAST({col} AS VARCHAR)) = 'Y' THEN TRUE ELSE FALSE END"
        return "FALSE"

    return f"""
        hvfhs_license_num,
        dispatching_base_num,
        CAST({orig} AS VARCHAR),
        request_datetime,
        {on_scene},
        pickup_datetime,
        dropoff_datetime,
        PULocationID,
        DOLocationID,
        trip_miles,
        TRY_CAST(trip_time AS INTEGER),
        base_passenger_fare,
        tolls,
        bcf,
        sales_tax,
        congestion_surcharge,
        COALESCE(airport_fee, 0.0),
        tips,
        driver_pay,
        {bool_col('shared_request_flag')},
        {bool_col('shared_match_flag')},
        {bool_col('access_a_ride_flag')},
        {bool_col('wav_request_flag')},
        {bool_col('wav_match_flag')},
        '{fname}', CAST({year} AS SMALLINT), CAST({month} AS TINYINT), FALSE, NULL
    """


def import_zones(console: Console) -> None:
    from src.config import RAW_DIR
    csv_path = RAW_DIR / "taxi_zone_lookup.csv"
    if not csv_path.exists():
        console.print("[yellow]taxi_zone_lookup.csv not found. Please download it first (Download Data menu).[/yellow]")
        return
    conn = get_connection()
    try:
        conn.execute("DELETE FROM taxi_zones")
        conn.execute(f"""
            INSERT INTO taxi_zones
            SELECT LocationID, Borough, Zone, service_zone
            FROM read_csv_auto('{str(csv_path).replace("'", "''")}')
        """)
        n = conn.execute("SELECT COUNT(*) FROM taxi_zones").fetchone()[0]
        console.print(f"  [green]✓[/green] Imported [bold]{n}[/bold] zones into taxi_zones")
    except Exception as e:
        console.print(f"  [red]Error:[/red] {e}")
    finally:
        conn.close()


_TABLE = {
    "yellow": "yellow_trips",
    "green":  "green_trips",
    "fhv":    "fhv_trips",
    "hvfhv":  "hvfhv_trips",
}
_SELECT_BUILDER = {
    "yellow": _yellow_select,
    "green":  _green_select,
    "fhv":    _fhv_select,
    "hvfhv":  _hvfhv_select,
}

# ── Core import ───────────────────────────────────────────────────────────────

def import_file(vtype: str, year: int, month: int, conn, console: Console, force: bool = False) -> bool:
    fname = parquet_filename(vtype, year, month)
    fpath = parquet_path(vtype, year, month)

    if not fpath.exists():
        console.print(f"  [dim]Not downloaded:[/dim] {fname}")
        return False

    # Check import_log
    already = conn.execute(
        "SELECT 1 FROM import_log WHERE filename = ?", [fname]
    ).fetchone()
    if already and not force:
        console.print(f"  [dim]Already imported:[/dim] {fname}")
        return False

    if force and already:
        conn.execute(f"DELETE FROM {_TABLE[vtype]} WHERE source_file = ?", [fname])
        conn.execute("DELETE FROM import_log WHERE filename = ?", [fname])

    path_str = str(fpath).replace("'", "''")
    builder  = _SELECT_BUILDER[vtype]
    select   = builder(conn, path_str, fname, year, month)
    sql      = f"INSERT INTO {_TABLE[vtype]} SELECT {select} FROM read_parquet('{path_str}')"

    console.print(f"  [cyan]→[/cyan] {fname} …", end="")
    try:
        conn.execute(sql)
        row_count = conn.execute(
            f"SELECT COUNT(*) FROM {_TABLE[vtype]} WHERE source_file = ?", [fname]
        ).fetchone()[0]
        size_mb = fpath.stat().st_size / 1e6
        conn.execute(
            "INSERT INTO import_log (filename, vehicle_type, year, month, row_count, file_size_mb) VALUES (?,?,?,?,?,?)",
            [fname, vtype, year, month, row_count, size_mb],
        )
        console.print(f"  [green]{row_count:,} rows[/green]")
        return True
    except Exception as e:
        console.print(f"\n  [red]Error:[/red] {e}")
        return False


def import_type(vtype: str, console: Console, force: bool = False) -> None:
    label = VEHICLE_LABELS[vtype]
    console.rule(f"[bold]{label}[/bold]")
    conn   = get_connection()
    start, end = DOWNLOAD_RANGE[vtype]
    targets = month_range(start, end)
    ok = fail = skip = 0
    for year, month in targets:
        result = import_file(vtype, year, month, conn, console, force=force)
        if result:
            ok += 1
        else:
            fname = parquet_filename(vtype, year, month)
            already = conn.execute("SELECT 1 FROM import_log WHERE filename=?", [fname]).fetchone()
            if already:
                skip += 1
            elif not parquet_path(vtype, year, month).exists():
                skip += 1
            else:
                fail += 1
    conn.close()
    console.print(f"\n  Imported: [green]{ok}[/green]  Skipped: [dim]{skip}[/dim]  Failed: [red]{fail}[/red]")


def import_all(console: Console, force: bool = False) -> None:
    for vtype in VEHICLE_TYPES:
        import_type(vtype, console, force=force)


# ── DB status display ─────────────────────────────────────────────────────────

def show_db_status(console: Console) -> None:
    if not DB_PATH.exists():
        console.print("[yellow]Database not initialized.[/yellow]")
        return

    conn = get_connection()

    console.print(f"\n[bold]Database:[/bold] {DB_PATH}\n")

    # Trip tables
    tbl = Table(box=box.SIMPLE, show_header=True, header_style="bold")
    tbl.add_column("Table",        style="cyan")
    tbl.add_column("Total Rows",   justify="right")
    tbl.add_column("Valid Rows",   justify="right")
    tbl.add_column("Invalid Rows", justify="right")

    grand_total = grand_valid = grand_invalid = 0
    for table in ["yellow_trips", "green_trips", "fhv_trips", "hvfhv_trips"]:
        try:
            row = conn.execute(f"""
                SELECT
                    COUNT(*)                              AS total,
                    COUNT(*) FILTER (WHERE NOT is_invalid) AS valid,
                    COUNT(*) FILTER (WHERE is_invalid)     AS invalid
                FROM {table}
            """).fetchone()
            total, valid, invalid = row
            grand_total   += total
            grand_valid   += valid
            grand_invalid += invalid
            tbl.add_row(
                table,
                f"{total:,}",
                f"[green]{valid:,}[/green]",
                f"[red]{invalid:,}[/red]",
            )
        except Exception:
            tbl.add_row(table, "[dim]—[/dim]", "[dim]—[/dim]", "[dim]—[/dim]")

    tbl.add_section()
    tbl.add_row(
        "[bold]Total[/bold]",
        f"[bold]{grand_total:,}[/bold]",
        f"[bold green]{grand_valid:,}[/bold green]",
        f"[bold red]{grand_invalid:,}[/bold red]",
    )
    console.print(tbl)

    # Lookup & audit tables
    console.print("\n[bold]Lookup & Audit Tables[/bold]")
    tbl2 = Table(box=box.SIMPLE, show_header=True, header_style="bold dim")
    tbl2.add_column("Table", style="dim")
    tbl2.add_column("Rows",  justify="right")
    for t in ["taxi_zones", "import_log"]:
        try:
            n = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            tbl2.add_row(t, f"{n:,}")
        except Exception:
            tbl2.add_row(t, "[dim]—[/dim]")
    console.print(tbl2)

    console.print("\n[dim]Views: trips, cleaned_trips[/dim]")
    conn.close()
