import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import seaborn as sns
from rich.console import Console
from rich.table import Table
from rich import box

from src.db import get_connection
from src.config import FIGURES_DIR
from src.analysis.colors import COLORS
SAMPLE = 300_000


def _ensure_figures():
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)


def _get_cached(conn, cache_table: str, query: str, console: Console):
    """Return cached rows if valid, else run query, cache, and return."""
    # Check if cache table exists and data hasn't changed since last cache
    exists = conn.execute(f"""
        SELECT COUNT(*) FROM information_schema.tables
        WHERE table_name = '{cache_table}'
    """).fetchone()[0]

    if exists:
        # Invalidate if cleaned_trips has more rows than when we cached
        cached_count = conn.execute(f"SELECT cached_row_count FROM {cache_table} LIMIT 1").fetchone()
        current_count = conn.execute("SELECT COUNT(*) FROM cleaned_trips").fetchone()[0]
        if cached_count and cached_count[0] == current_count:
            return conn.execute(f"SELECT * EXCLUDE (cached_row_count) FROM {cache_table}").fetchall()

    console.print(f"[dim]Computing {cache_table} (first run, may take a while)…[/dim]")
    rows = conn.execute(query).fetchall()
    current_count = conn.execute("SELECT COUNT(*) FROM cleaned_trips").fetchone()[0]

    # Persist to cache table
    conn.execute(f"DROP TABLE IF EXISTS {cache_table}")
    cols = ", ".join(f"c{i}" for i in range(len(rows[0])))
    placeholders = ", ".join("?" * len(rows[0]))
    col_defs = ", ".join(f"c{i} DOUBLE" for i in range(len(rows[0])))
    # First column is vehicle_type (VARCHAR), rest are DOUBLE
    col_defs = "c0 VARCHAR, " + ", ".join(f"c{i} DOUBLE" for i in range(1, len(rows[0])))
    conn.execute(f"CREATE TABLE {cache_table} ({col_defs}, cached_row_count BIGINT)")
    for r in rows:
        conn.execute(
            f"INSERT INTO {cache_table} VALUES ({placeholders}, ?)",
            list(r) + [current_count],
        )
    return rows


def run_core_metrics(console: Console, conn=None) -> None:
    console.rule("[bold]2.1 Core Trip Metrics[/bold]")
    _close = conn is None
    if _close:
        conn = get_connection()
    query = """
        WITH base AS (
            SELECT
                vehicle_type,
                trip_distance,
                fare_amount,
                tip_amount,
                passenger_count,
                DATEDIFF('minute', pickup_datetime, dropoff_datetime) AS dur
            FROM cleaned_trips
            WHERE vehicle_type != 'fhv'
        )
        SELECT
            vehicle_type,
            COUNT(*)                                      AS n,
            ROUND(AVG(trip_distance), 2)                  AS avg_dist,
            ROUND(MEDIAN(trip_distance), 2)               AS med_dist,
            ROUND(STDDEV(trip_distance), 2)               AS std_dist,
            ROUND(AVG(fare_amount), 2)                    AS avg_fare,
            ROUND(MEDIAN(fare_amount), 2)                 AS med_fare,
            ROUND(STDDEV(fare_amount), 2)                 AS std_fare,
            ROUND(AVG(tip_amount), 2)                     AS avg_tip,
            ROUND(MEDIAN(tip_amount), 2)                  AS med_tip,
            ROUND(AVG(dur), 2)                            AS avg_dur,
            ROUND(MEDIAN(dur), 2)                         AS med_dur,
            ROUND(AVG(passenger_count), 2)                AS avg_pax
        FROM base
        GROUP BY vehicle_type
        ORDER BY n DESC
    """
    rows = _get_cached(conn, "cache_core_metrics", query, console)
    if _close:
        conn.close()

    tbl = Table(box=box.SIMPLE, header_style="bold")
    tbl.add_column("Metric",     style="cyan", width=22)
    for r in rows:
        tbl.add_column(r[0].upper(), justify="right")

    metrics = [
        ("N (valid)", [f"{r[1]:,}" for r in rows]),
        ("Avg Distance (mi)", [str(r[2]) for r in rows]),
        ("Median Distance",   [str(r[3]) for r in rows]),
        ("Std Distance",      [str(r[4]) for r in rows]),
        ("Avg Fare ($)",      [f"${r[5]}" for r in rows]),
        ("Median Fare",       [f"${r[6]}" for r in rows]),
        ("Std Fare",          [f"${r[7]}" for r in rows]),
        ("Avg Tip ($)",       [f"${r[8]}" for r in rows]),
        ("Median Tip",        [f"${r[9]}" for r in rows]),
        ("Avg Duration (min)",[str(r[10]) for r in rows]),
        ("Median Duration",   [str(r[11]) for r in rows]),
        ("Avg Passengers",    [str(r[12]) if r[12] else "—" for r in rows]),
    ]
    for label, vals in metrics:
        tbl.add_row(label, *vals)
    console.print(tbl)
    console.print("[dim]Note: FHV excluded (no fare/distance/passenger data)[/dim]")


def run_fare_distribution(console: Console, conn=None) -> None:
    console.rule("[bold]2.2 Fare Distribution & Percentiles[/bold]")
    _close = conn is None
    if _close:
        conn = get_connection()

    # Percentile table
    prows = _get_cached(conn, "cache_fare_percentiles", """
        SELECT
            vehicle_type,
            ROUND(PERCENTILE_CONT(0.10) WITHIN GROUP (ORDER BY fare_amount), 2) AS p10,
            ROUND(PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY fare_amount), 2) AS p25,
            ROUND(PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY fare_amount), 2) AS p50,
            ROUND(PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY fare_amount), 2) AS p75,
            ROUND(PERCENTILE_CONT(0.90) WITHIN GROUP (ORDER BY fare_amount), 2) AS p90,
            ROUND(PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY fare_amount), 2) AS p95,
            ROUND(PERCENTILE_CONT(0.99) WITHIN GROUP (ORDER BY fare_amount), 2) AS p99
        FROM cleaned_trips
        WHERE vehicle_type IN ('yellow', 'hvfhv') AND fare_amount IS NOT NULL
        GROUP BY vehicle_type
    """, console)

    tbl = Table(box=box.SIMPLE, header_style="bold")
    tbl.add_column("Percentile", style="cyan")
    for r in prows:
        tbl.add_column(r[0].upper(), justify="right")
    for label, idx in [("P10",1),("P25",2),("P50 (Median)",3),("P75",4),("P90",5),("P95",6),("P99",7)]:
        tbl.add_row(label, *[f"${r[idx]}" for r in prows])
    console.print(tbl)

    # Sample for KDE
    sample = conn.execute(f"""
        SELECT vehicle_type, fare_amount
        FROM cleaned_trips
        WHERE vehicle_type IN ('yellow', 'hvfhv')
          AND fare_amount BETWEEN 1 AND 100
        USING SAMPLE {SAMPLE}
    """).df()

    if _close:
        conn.close()

    _ensure_figures()
    fig, ax = plt.subplots(figsize=(10, 5))
    for vtype, color in [("yellow", COLORS["yellow"]), ("hvfhv", COLORS["hvfhv"])]:
        d = sample[sample.vehicle_type == vtype]["fare_amount"]
        sns.kdeplot(d, ax=ax, label=vtype.upper(), color=color, fill=True, alpha=0.35)
        med = d.median()
        ax.axvline(med, color=color, linestyle="--", linewidth=1.2, alpha=0.8)
        ax.text(med + 0.5, 0.92, f"med=${med:.0f}",
                transform=ax.get_xaxis_transform(), color=color, fontsize=8, va="top")
    ax.axvline(70, color="black", linestyle=":", linewidth=1, label="$70 JFK flat fare")
    ax.set_xlim(0, 100)
    ax.set_xlabel("Fare Amount ($)")
    ax.set_ylabel("Density")
    ax.set_title("Fare Amount Distribution — Yellow Taxi vs HVFHV")
    ax.legend()
    ax.grid(alpha=0.3)
    plt.tight_layout()
    out = FIGURES_DIR / "fare_distribution.png"
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    console.print(f"[green]Saved:[/green] {out}")


def run_distance_distribution(console: Console, conn=None) -> None:
    console.rule("[bold]2.3 Distance Distribution & Percentiles[/bold]")
    _close = conn is None
    if _close:
        conn = get_connection()

    prows = _get_cached(conn, "cache_distance_percentiles", """
        SELECT
            vehicle_type,
            ROUND(PERCENTILE_CONT(0.10) WITHIN GROUP (ORDER BY trip_distance), 2) AS p10,
            ROUND(PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY trip_distance), 2) AS p25,
            ROUND(PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY trip_distance), 2) AS p50,
            ROUND(PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY trip_distance), 2) AS p75,
            ROUND(PERCENTILE_CONT(0.90) WITHIN GROUP (ORDER BY trip_distance), 2) AS p90,
            ROUND(PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY trip_distance), 2) AS p95,
            ROUND(PERCENTILE_CONT(0.99) WITHIN GROUP (ORDER BY trip_distance), 2) AS p99
        FROM cleaned_trips
        WHERE vehicle_type IN ('yellow', 'hvfhv') AND trip_distance IS NOT NULL
        GROUP BY vehicle_type
    """, console)

    tbl = Table(box=box.SIMPLE, header_style="bold")
    tbl.add_column("Percentile", style="cyan")
    for r in prows:
        tbl.add_column(r[0].upper(), justify="right")
    for label, idx in [("P10",1),("P25",2),("P50 (Median)",3),("P75",4),("P90",5),("P95",6),("P99",7)]:
        tbl.add_row(label, *[f"{r[idx]} mi" for r in prows])
    console.print(tbl)

    # Distance + duration boxplots
    sample = conn.execute(f"""
        SELECT
            vehicle_type,
            trip_distance,
            DATEDIFF('minute', pickup_datetime, dropoff_datetime) AS duration_min
        FROM cleaned_trips
        WHERE vehicle_type IN ('yellow', 'hvfhv')
          AND trip_distance BETWEEN 0.1 AND 50
          AND DATEDIFF('minute', pickup_datetime, dropoff_datetime) BETWEEN 1 AND 120
        USING SAMPLE {SAMPLE}
    """).df()

    if _close:
        conn.close()

    _ensure_figures()
    fig, axes = plt.subplots(1, 2, figsize=(12, 5))
    fig.suptitle("Trip Distance vs Duration — Yellow vs HVFHV", fontweight="bold")

    for ax, col, ylabel, title in [
        (axes[0], "trip_distance",  "Miles",   "Trip Distance"),
        (axes[1], "duration_min",   "Minutes", "Trip Duration"),
    ]:
        data_plot = [
            sample[sample.vehicle_type == v][col].dropna()
            for v in ["yellow", "hvfhv"]
        ]
        bp = ax.boxplot(data_plot, labels=["Yellow", "HVFHV"],
                        patch_artist=True, showfliers=False)
        for patch, color in zip(bp["boxes"], [COLORS["yellow"], COLORS["hvfhv"]]):
            patch.set_facecolor(color)
            patch.set_alpha(0.7)
        # Annotate median on each box
        for i, (med_line, series) in enumerate(zip(bp["medians"], data_plot)):
            med_val = series.median()
            ax.text(i + 1, med_val, f" {med_val:.1f}", va="center", fontsize=8, fontweight="bold")
        ax.set_ylabel(ylabel)
        ax.set_title(title)
        ax.grid(axis="y", alpha=0.3)

    plt.tight_layout()
    out = FIGURES_DIR / "distance_duration_comparison.png"
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    console.print(f"[green]Saved:[/green] {out}")


def run_all(console: Console) -> None:
    conn = get_connection()
    run_core_metrics(console, conn)
    run_fare_distribution(console, conn)
    run_distance_distribution(console, conn)
    conn.close()
