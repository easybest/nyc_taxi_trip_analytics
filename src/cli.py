from rich.console import Console
from rich.panel import Panel
from rich.rule import Rule

from src.config import VEHICLE_TYPES, VEHICLE_LABELS

console = Console()


def _prompt(label: str = "Select", default: str = "0") -> str:
    val = console.input(f"\n[bold yellow]{label}[/bold yellow] [dim]({default})[/dim] > ").strip()
    return val if val else default


def _menu(title: str, options: list[tuple[str, str]]) -> str:
    console.print()
    console.print(Panel(
        "\n".join(f"  [bold yellow]{k}[/bold yellow]  {desc}" for k, desc in options),
        title=f"[bold cyan]{title}[/bold cyan]",
        border_style="cyan",
        padding=(0, 2),
    ))
    return _prompt()


# ── Setup sub-menus ───────────────────────────────────────────────────────────

def _menu_database() -> None:
    from src.setup import database
    while True:
        choice = _menu("Database", [
            ("1", "Test Connection"),
            ("2", "Initialize Tables"),
            ("3", "List Tables"),
            ("4", "Truncate Data"),
            ("5", "Drop All Tables"),
            ("0", "Back"),
        ])
        if choice == "1":
            database.test_connection(console)
        elif choice == "2":
            database.init(console)
        elif choice == "3":
            database.list_tables(console)
        elif choice == "4":
            confirm = _prompt("Truncate will delete ALL rows. Type YES to confirm")
            if confirm == "YES":
                database.truncate_all(console)
        elif choice == "5":
            confirm = _prompt("Drop will delete ALL tables and views. Type YES to confirm")
            if confirm == "YES":
                database.drop_all(console)
        elif choice == "0":
            break


def _menu_download_all(download) -> None:
    while True:
        choice = _menu("Download All Types", [
            ("1", "Yellow Taxi"),
            ("2", "Green Taxi"),
            ("3", "For-Hire Vehicle (FHV)"),
            ("4", "High Volume FHV (HVFHV)"),
            ("5", "All types"),
            ("0", "Back"),
        ])
        if choice == "1":
            download.download_type("yellow", console)
        elif choice == "2":
            download.download_type("green", console)
        elif choice == "3":
            download.download_type("fhv", console)
        elif choice == "4":
            download.download_type("hvfhv", console)
        elif choice == "5":
            download.download_all(console)
        elif choice == "0":
            break


def _menu_download_year(download) -> None:
    from src.config import DOWNLOAD_RANGE, month_range, parquet_filename, parquet_path, BASE_URL, FILE_PREFIX
    while True:
        choice = _menu("Download Specific Year", [
            ("1", "2023"),
            ("2", "2024"),
            ("3", "2025"),
            ("0", "Back"),
        ])
        year_map = {"1": 2023, "2": 2024, "3": 2025}
        if choice in year_map:
            y = year_map[choice]
            for vtype in VEHICLE_TYPES:
                start, end = DOWNLOAD_RANGE[vtype]
                targets = [(yr, m) for yr, m in month_range(start, end) if yr == y]
                if not targets:
                    continue
                download.download_type(vtype, console)
        elif choice == "0":
            break


def _menu_download() -> None:
    from src.setup import download
    while True:
        choice = _menu("Download Data", [
            ("1", "View downloaded files status"),
            ("2", "Download by vehicle type"),
            ("3", "Download by year"),
            ("4", "Re-download all (force overwrite)"),
            ("0", "Back"),
        ])
        if choice == "1":
            download.show_status(console)
        elif choice == "2":
            _menu_download_all(download)
        elif choice == "3":
            _menu_download_year(download)
        elif choice == "4":
            download.download_all(console, force=True)
        elif choice == "0":
            break


def _menu_import_type(import_data) -> None:
    while True:
        choice = _menu("Import Specific Vehicle Type", [
            ("1", "Yellow Taxi"),
            ("2", "Green Taxi"),
            ("3", "For-Hire Vehicle (FHV)"),
            ("4", "High Volume FHV (HVFHV)"),
            ("0", "Back"),
        ])
        vtype_map = {"1": "yellow", "2": "green", "3": "fhv", "4": "hvfhv"}
        if choice in vtype_map:
            import_data.import_type(vtype_map[choice], console)
        elif choice == "0":
            break


def _menu_import() -> None:
    from src.setup import import_data
    while True:
        choice = _menu("Import Data", [
            ("1", "View database tables status"),
            ("2", "Import all downloaded files"),
            ("3", "Import specific vehicle type"),
            ("4", "Import taxi zones"),
            ("5", "Force re-import all"),
            ("0", "Back"),
        ])
        if choice == "1":
            import_data.show_db_status(console)
        elif choice == "2":
            import_data.import_all(console)
        elif choice == "3":
            _menu_import_type(import_data)
        elif choice == "4":
            import_data.import_zones(console)
        elif choice == "5":
            confirm = _prompt("Re-import will delete and re-load all data. Type YES to confirm")
            if confirm == "YES":
                import_data.import_all(console, force=True)
        elif choice == "0":
            break


def _menu_cleaning() -> None:
    from src.setup import cleaning
    while True:
        choice = _menu("Data Cleaning", [
            ("1", "Preview cleaning (count affected rows, no changes)"),
            ("2", "Run cleaning (tag invalid records)"),
            ("3", "View cleaning report"),
            ("4", "Reset all data to uncleaned state"),
            ("0", "Back"),
        ])
        if choice == "1":
            cleaning.preview(console)
        elif choice == "2":
            cleaning.run(console)
        elif choice == "3":
            cleaning._show_report(console)
        elif choice == "4":
            confirm = _prompt("Reset will clear is_invalid flags for ALL rows. Type YES to confirm")
            if confirm == "YES":
                cleaning.reset(console)
        elif choice == "0":
            break


def _setup_menu() -> None:
    while True:
        choice = _menu("Initial Setup", [
            ("1", "Database    — initialize taxi.duckdb, create tables & views"),
            ("2", "Download Data — fetch TLC parquet files"),
            ("3", "Import Data  — load parquet into DuckDB"),
            ("4", "Data Cleaning — tag invalid records"),
            ("0", "Back"),
        ])
        if choice == "1":
            _menu_database()
        elif choice == "2":
            _menu_download()
        elif choice == "3":
            _menu_import()
        elif choice == "4":
            _menu_cleaning()
        elif choice == "0":
            break


# ── Analysis sub-menus ────────────────────────────────────────────────────────

def _analysis_menu() -> None:
    while True:
        choice = _menu("Data Analysis", [
            ("1", "Dataset Overview"),
            ("2", "Descriptive Statistics"),
            ("3", "Temporal Analysis"),
            ("4", "Spatial Analysis"),
            ("5", "Fare & Distance Analysis"),
            ("6", "Run All & Export All Figures"),
            ("0", "Back"),
        ])
        if choice == "1":
            from src.analysis import overview
            overview.run(console)
        elif choice == "2":
            _descriptive_menu()
        elif choice == "3":
            _temporal_menu()
        elif choice == "4":
            _spatial_menu()
        elif choice == "5":
            _fare_menu()
        elif choice == "6":
            _run_all_analyses()
        elif choice == "0":
            break


def _descriptive_menu() -> None:
    from src.analysis import descriptive
    while True:
        choice = _menu("Descriptive Statistics", [
            ("1", "Core trip metrics (distance, fare, duration)"),
            ("2", "Fare distribution & percentiles"),
            ("3", "Distance distribution & percentiles"),
            ("4", "Run all"),
            ("0", "Back"),
        ])
        if choice == "1":
            descriptive.run_core_metrics(console)
        elif choice == "2":
            descriptive.run_fare_distribution(console)
        elif choice == "3":
            descriptive.run_distance_distribution(console)
        elif choice == "4":
            descriptive.run_all(console)
        elif choice == "0":
            break


def _temporal_menu() -> None:
    from src.analysis import temporal
    while True:
        choice = _menu("Temporal Analysis", [
            ("1", "Hourly patterns"),
            ("2", "Day-of-week patterns"),
            ("3", "Monthly & seasonal trends"),
            ("4", "Peak vs off-peak summary"),
            ("5", "Spatiotemporal-seasonal heatmap (Yellow)"),
            ("6", "Spatiotemporal-seasonal heatmap (HVFHV)"),
            ("7", "Seasonal year-over-year volume"),
            ("8", "Run all"),
            ("0", "Back"),
        ])
        if choice == "1":
            temporal.run_hourly(console)
        elif choice == "2":
            temporal.run_dow(console)
        elif choice == "3":
            temporal.run_monthly_seasonal(console)
        elif choice == "4":
            temporal.run_peak_summary(console)
        elif choice == "5":
            temporal.run_spatio_seasonal("yellow", console)
        elif choice == "6":
            temporal.run_spatio_seasonal("hvfhv", console)
        elif choice == "7":
            temporal.run_yoy(console)
        elif choice == "8":
            temporal.run_all(console)
        elif choice == "0":
            break


def _spatial_menu() -> None:
    from src.analysis import spatial
    while True:
        choice = _menu("Spatial Analysis", [
            ("1", "Borough-level distribution"),
            ("2", "Top pickup zones"),
            ("3", "Pickup density map"),
            ("4", "Top drop-off zones"),
            ("5", "Top origin-destination pairs"),
            ("6", "Green taxi spatial patterns"),
            ("7", "Zone concentration (Pareto)"),
            ("8", "Supply-demand imbalance"),
            ("9", "Run all"),
            ("0", "Back"),
        ])
        if choice == "1":
            spatial.run_borough_distribution(console)
        elif choice == "2":
            spatial.run_top_pickup_zones(console)
        elif choice == "3":
            spatial.run_pickup_density_map(console)
        elif choice == "4":
            spatial.run_top_dropoff_zones(console)
        elif choice == "5":
            spatial.run_od_pairs(console)
        elif choice == "6":
            spatial.run_green_spatial(console)
        elif choice == "7":
            spatial.run_pareto(console)
        elif choice == "8":
            spatial.run_od_imbalance(console)
        elif choice == "9":
            spatial.run_all(console)
        elif choice == "0":
            break


def _fare_menu() -> None:
    from src.analysis import fare
    while True:
        choice = _menu("Fare & Distance Analysis", [
            ("1", "Speed distribution"),
            ("2", "Fare-distance simple regression"),
            ("3", "Fare determinants — Yellow (multivariate OLS)"),
            ("4", "Fare determinants — HVFHV (multivariate OLS)"),
            ("5", "Fare determinants — Yellow vs HVFHV comparison"),
            ("6", "Tip analysis"),
            ("7", "Run all"),
            ("0", "Back"),
        ])
        if choice == "1":
            fare.run_speed(console)
        elif choice == "2":
            fare.run_fare_distance_regression(console)
        elif choice == "3":
            fare.run_fare_determinants(console)
        elif choice == "4":
            fare.run_fare_determinants_hvfhv(console)
        elif choice == "5":
            fare.run_fare_determinants_comparison(console)
        elif choice == "6":
            fare.run_tip_analysis(console)
        elif choice == "7":
            fare.run_all(console)
        elif choice == "0":
            break


def _run_all_analyses() -> None:
    from src.analysis import overview, descriptive, temporal, spatial, fare
    console.rule("[bold]Run All Analyses[/bold]")
    overview.run(console)
    descriptive.run_all(console)
    temporal.run_all(console)
    spatial.run_all(console)
    fare.run_all(console)
    console.rule("[bold green]All figures saved to report/figures/[/bold green]")


# ── Entry point ───────────────────────────────────────────────────────────────

def main_menu() -> None:
    while True:
        choice = _menu("NYC Taxi Trip Analytics", [
            ("1", "Initial Setup"),
            ("2", "Data Analysis"),
            ("0", "Exit"),
        ])
        if choice == "1":
            _setup_menu()
        elif choice == "2":
            _analysis_menu()
        elif choice == "0":
            console.print("\n[dim]Goodbye.[/dim]\n")
            break
