from __future__ import annotations

from dataclasses import dataclass

from rich.console import Console
from rich.table import Table
from rich import box

from src.db import get_connection
from src.config import VEHICLE_LABELS


# ── Rule definition ───────────────────────────────────────────────────────────

@dataclass(frozen=True)
class CleaningRule:
    name: str
    label: str
    condition: str


def _dur(pickup: str = "pickup_datetime", dropoff: str = "dropoff_datetime") -> str:
    return f"DATEDIFF('second', {pickup}, {dropoff})"


def _metered_rules() -> list[CleaningRule]:
    """Rules shared by Yellow and Green taxi (metered trips)."""
    dur = _dur()
    return [
        CleaningRule(
            "null_datetime",
            "Pickup or dropoff datetime is NULL",
            "pickup_datetime IS NULL OR dropoff_datetime IS NULL",
        ),
        CleaningRule(
            "reversed_datetime",
            "Pickup time >= dropoff time",
            "pickup_datetime >= dropoff_datetime",
        ),
        CleaningRule(
            "wrong_month",
            "Pickup not in source file month",
            "YEAR(pickup_datetime) != source_year OR MONTH(pickup_datetime) != source_month",
        ),
        CleaningRule(
            "invalid_location",
            "Location ID outside NYC (1–263)",
            "pu_location_id NOT BETWEEN 1 AND 263 OR do_location_id NOT BETWEEN 1 AND 263",
        ),
        CleaningRule(
            "invalid_fare",
            "Negative/zero/excessive fare (>$500 & <50 mi)",
            "fare_amount <= 0 OR total_amount <= 0 OR (fare_amount > 500 AND trip_distance < 50)",
        ),
        CleaningRule(
            "suspicious_trip",
            "Zero distance with fare, or trip < 1 min",
            f"(trip_distance = 0 AND fare_amount > 0) OR {dur} < 60",
        ),
        CleaningRule(
            "excessive_duration",
            "Trip duration > 24 hours",
            f"{dur} > 86400",
        ),
        CleaningRule(
            "excessive_distance",
            "Trip distance > 200 miles",
            "trip_distance > 200",
        ),
        CleaningRule(
            "excessive_speed",
            "Average speed > 100 mph",
            f"trip_distance > 0 AND {dur} > 0 AND trip_distance / ({dur} / 3600.0) > 100",
        ),
    ]


_FHV_DUR  = _dur()
_HVFHV_DUR = _dur()

RULES: dict[str, list[CleaningRule]] = {
    "yellow": _metered_rules(),
    "green":  _metered_rules(),
    "fhv": [
        CleaningRule(
            "null_datetime",
            "Pickup or dropoff datetime is NULL",
            "pickup_datetime IS NULL OR dropoff_datetime IS NULL",
        ),
        CleaningRule(
            "reversed_datetime",
            "Pickup time >= dropoff time",
            "pickup_datetime >= dropoff_datetime",
        ),
        CleaningRule(
            "wrong_month",
            "Pickup not in source file month",
            "YEAR(pickup_datetime) != source_year OR MONTH(pickup_datetime) != source_month",
        ),
        CleaningRule(
            "invalid_location",
            "Location ID outside NYC (1–263)",
            "pu_location_id NOT BETWEEN 1 AND 263 OR do_location_id NOT BETWEEN 1 AND 263",
        ),
        CleaningRule(
            "short_duration",
            "Trip duration < 1 min",
            f"{_FHV_DUR} < 60",
        ),
        CleaningRule(
            "excessive_duration",
            "Trip duration > 24 hours",
            f"{_FHV_DUR} > 86400",
        ),
    ],
    "hvfhv": [
        CleaningRule(
            "null_datetime",
            "Pickup or dropoff datetime is NULL",
            "pickup_datetime IS NULL OR dropoff_datetime IS NULL",
        ),
        CleaningRule(
            "reversed_datetime",
            "Pickup time >= dropoff time",
            "pickup_datetime >= dropoff_datetime",
        ),
        CleaningRule(
            "wrong_month",
            "Pickup not in source file month",
            "YEAR(pickup_datetime) != source_year OR MONTH(pickup_datetime) != source_month",
        ),
        CleaningRule(
            "invalid_location",
            "Location ID outside NYC (1–263)",
            "pu_location_id NOT BETWEEN 1 AND 263 OR do_location_id NOT BETWEEN 1 AND 263",
        ),
        CleaningRule(
            "invalid_fare",
            "Negative/zero/excessive fare (>$500 & <50 mi)",
            "base_passenger_fare <= 0 OR (base_passenger_fare > 500 AND trip_miles < 50)",
        ),
        CleaningRule(
            "suspicious_trip",
            "Zero distance with fare, or trip < 1 min",
            f"(trip_miles = 0 AND base_passenger_fare > 0) OR {_HVFHV_DUR} < 60",
        ),
        CleaningRule(
            "excessive_duration",
            "Trip duration > 24 hours",
            f"{_HVFHV_DUR} > 86400",
        ),
        CleaningRule(
            "excessive_distance",
            "Trip distance > 200 miles",
            "trip_miles > 200",
        ),
        CleaningRule(
            "excessive_speed",
            "Average speed > 100 mph",
            "trip_miles > 0 AND trip_time > 0 AND trip_miles / (trip_time / 3600.0) > 100",
        ),
    ],
}

_TABLE = {
    "yellow": "yellow_trips",
    "green":  "green_trips",
    "fhv":    "fhv_trips",
    "hvfhv":  "hvfhv_trips",
}


# ── Core operations ───────────────────────────────────────────────────────────

def preview_cleaning(vtype: str) -> tuple[int, list[tuple[CleaningRule, int]]]:
    """Return (total_rows, [(rule, affected_rows), ...]) without marking anything."""
    table = _TABLE[vtype]
    conn  = get_connection()
    total = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    results = []
    for rule in RULES[vtype]:
        n = conn.execute(
            f"SELECT COUNT(*) FROM {table}"
            f" WHERE is_invalid = FALSE AND ({rule.condition})"
        ).fetchone()[0]
        results.append((rule, n))
    conn.close()
    return total, results


def run_cleaning(vtype: str) -> list[tuple[CleaningRule, int]]:
    """Execute rules sequentially by month to limit memory usage.

    Returns [(rule, rows_marked), ...].
    """
    table  = _TABLE[vtype]
    conn   = get_connection()
    rules  = RULES[vtype]

    # Accumulate counts per rule across all months
    counts: dict[str, int] = {r.name: 0 for r in rules}

    months = conn.execute(
        f"SELECT DISTINCT source_year, source_month FROM {table}"
        f" ORDER BY source_year, source_month"
    ).fetchall()

    for year, month in months:
        batch = f"source_year = {year} AND source_month = {month}"
        for rule in rules:
            n = conn.execute(
                f"SELECT COUNT(*) FROM {table}"
                f" WHERE is_invalid = FALSE AND {batch} AND ({rule.condition})"
            ).fetchone()[0]
            if n > 0:
                conn.execute(
                    f"UPDATE {table}"
                    f" SET is_invalid = TRUE, invalid_reason = '{rule.name}'"
                    f" WHERE is_invalid = FALSE AND {batch} AND ({rule.condition})"
                )
                counts[rule.name] += n

    conn.close()
    return [(r, counts[r.name]) for r in rules]


def reset(console: Console) -> None:
    """Reset all trip tables to uncleaned state."""
    conn = get_connection()
    for table in _TABLE.values():
        try:
            conn.execute(f"UPDATE {table} SET is_invalid = FALSE, invalid_reason = NULL")
            console.print(f"  [green]✓[/green] Reset {table}")
        except Exception as e:
            console.print(f"  [red]✗[/red] {table}: {e}")
    conn.close()


# ── Display helpers ───────────────────────────────────────────────────────────

def _print_preview(
    vtype: str,
    total: int,
    results: list[tuple[CleaningRule, int]],
    console: Console,
) -> None:
    label = VEHICLE_LABELS[vtype]
    tbl = Table(
        title=f"Cleaning Preview — {label} ({total:,} rows)",
        title_style="bold",
        box=box.SIMPLE,
        header_style="bold",
    )
    tbl.add_column("#",        style="dim", justify="right")
    tbl.add_column("Rule",     style="cyan")
    tbl.add_column("Description")
    tbl.add_column("Affected", justify="right")
    tbl.add_column("%",        justify="right")

    total_affected = 0
    for i, (rule, n) in enumerate(results, 1):
        pct   = n / total * 100 if total else 0
        style = "red" if n > 0 else "dim"
        tbl.add_row(
            str(i), rule.name, rule.label,
            f"[{style}]{n:,}[/{style}]",
            f"[{style}]{pct:.2f}%[/{style}]",
        )
        total_affected += n

    console.print(tbl)
    console.print(
        f"  [dim]Note: rules may overlap; actual marked rows may be fewer than {total_affected:,}.[/dim]"
    )


def _print_results(
    vtype: str,
    results: list[tuple[CleaningRule, int]],
    console: Console,
) -> None:
    label = VEHICLE_LABELS[vtype]
    total = sum(n for _, n in results)
    tbl = Table(
        title=f"Cleaning Results — {label}",
        title_style="bold",
        box=box.SIMPLE,
        header_style="bold",
    )
    tbl.add_column("Rule",    style="cyan")
    tbl.add_column("Description")
    tbl.add_column("Marked",  justify="right")

    for rule, n in results:
        style = "red" if n > 0 else "dim"
        tbl.add_row(rule.name, rule.label, f"[{style}]{n:,}[/{style}]")

    tbl.add_section()
    tbl.add_row("[bold]Total marked[/bold]", "", f"[bold]{total:,}[/bold]")
    console.print(tbl)


# ── Public API ────────────────────────────────────────────────────────────────

def run(console: Console) -> None:
    """Run all cleaning rules across all vehicle types."""
    for vtype in ["yellow", "green", "fhv", "hvfhv"]:
        console.rule(f"[bold]{VEHICLE_LABELS[vtype]}[/bold]")
        results = run_cleaning(vtype)
        _print_results(vtype, results, console)

    console.print()
    _show_report(console)


def preview(console: Console) -> None:
    """Preview how many rows each rule would affect, without marking."""
    for vtype in ["yellow", "green", "fhv", "hvfhv"]:
        console.rule(f"[bold]{VEHICLE_LABELS[vtype]}[/bold]")
        total, results = preview_cleaning(vtype)
        _print_preview(vtype, total, results, console)


def _show_report(console: Console) -> None:
    conn = get_connection()

    console.rule("[bold]Cleaning Summary[/bold]")
    tbl = Table(box=box.SIMPLE, show_header=True, header_style="bold")
    tbl.add_column("Vehicle",   style="cyan")
    tbl.add_column("Total",     justify="right")
    tbl.add_column("Valid",     justify="right")
    tbl.add_column("Invalid",   justify="right")
    tbl.add_column("Retention", justify="right")

    grand_total = grand_valid = grand_invalid = 0
    for vtype, table in _TABLE.items():
        try:
            row = conn.execute(f"""
                SELECT
                    COUNT(*),
                    COUNT(*) FILTER (WHERE NOT is_invalid),
                    COUNT(*) FILTER (WHERE is_invalid)
                FROM {table}
            """).fetchone()
            total, valid, invalid = row
            pct = valid / total * 100 if total else 0
            grand_total   += total
            grand_valid   += valid
            grand_invalid += invalid
            tbl.add_row(
                VEHICLE_LABELS[vtype], f"{total:,}",
                f"[green]{valid:,}[/green]",
                f"[red]{invalid:,}[/red]",
                f"{pct:.1f}%",
            )
        except Exception:
            tbl.add_row(VEHICLE_LABELS[vtype], "—", "—", "—", "—")

    tbl.add_section()
    grand_pct = grand_valid / grand_total * 100 if grand_total else 0
    tbl.add_row(
        "[bold]Total[/bold]",
        f"[bold]{grand_total:,}[/bold]",
        f"[bold green]{grand_valid:,}[/bold green]",
        f"[bold red]{grand_invalid:,}[/bold red]",
        f"[bold]{grand_pct:.1f}%[/bold]",
    )
    console.print(tbl)

    # Reason breakdown per table
    for vtype, table in _TABLE.items():
        try:
            rows = conn.execute(f"""
                SELECT invalid_reason, COUNT(*) AS n
                FROM {table}
                WHERE is_invalid = TRUE
                GROUP BY invalid_reason
                ORDER BY n DESC
            """).fetchall()
            if not rows:
                continue
            total_inv = sum(r[1] for r in rows)
            console.print(f"\n  [bold]{VEHICLE_LABELS[vtype]}[/bold] invalid reasons:")
            for reason, n in rows:
                pct = n / total_inv * 100
                console.print(f"    [dim]{reason:<25}[/dim] {n:>10,}   {pct:5.1f}%")
        except Exception:
            pass

    conn.close()
