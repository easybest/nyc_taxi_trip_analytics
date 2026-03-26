import requests
from pathlib import Path
from rich.console import Console
from rich.progress import (
    Progress, TaskID, BarColumn, DownloadColumn,
    TransferSpeedColumn, TimeRemainingColumn, TextColumn,
)
from rich.table import Table
from rich import box

from src.config import (
    VEHICLE_TYPES, VEHICLE_LABELS, FILE_PREFIX, DOWNLOAD_RANGE,
    TLC_AVAILABLE_FROM, TLC_AVAILABLE_TO,
    BASE_URL, ZONES_CSV, RAW_DIR, DB_PATH,
    month_range, parquet_filename, parquet_path,
)
from src.db import get_connection

_RETRY = 3


def _download_file(
    url: str, dest: Path, console: Console,
    progress: "Progress | None" = None, task: "TaskID | None" = None,
) -> bool:
    """Stream-download url to dest. Returns True on success.

    If progress+task are provided, updates that task in-place (single-line mode).
    Otherwise falls back to a transient per-file Progress bar.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".parquet.tmp")
    for attempt in range(1, _RETRY + 1):
        try:
            head = requests.head(url, timeout=10)
            if head.status_code == 404:
                return False
            head.raise_for_status()
            total = int(head.headers.get("Content-Length", 0))

            if progress is not None and task is not None:
                # Update description and reset progress for this file
                progress.reset(task, total=total or None)
                progress.update(task, description=f"  {dest.name}")
                with requests.get(url, stream=True, timeout=60) as r:
                    r.raise_for_status()
                    with open(tmp, "wb") as f:
                        for chunk in r.iter_content(chunk_size=1 << 20):
                            f.write(chunk)
                            progress.advance(task, len(chunk))
            else:
                with Progress(
                    TextColumn("[progress.description]{task.description}"),
                    BarColumn(),
                    DownloadColumn(),
                    TransferSpeedColumn(),
                    TimeRemainingColumn(),
                    console=console,
                    transient=True,
                ) as _prog:
                    _task = _prog.add_task(f"  {dest.name}", total=total or None)
                    with requests.get(url, stream=True, timeout=60) as r:
                        r.raise_for_status()
                        with open(tmp, "wb") as f:
                            for chunk in r.iter_content(chunk_size=1 << 20):
                                f.write(chunk)
                                _prog.advance(_task, len(chunk))

            tmp.rename(dest)
            return True
        except Exception as e:
            if tmp.exists():
                tmp.unlink()
            if attempt < _RETRY:
                console.print(f"  [yellow]Retry {attempt}/{_RETRY}:[/yellow] {e}")
            else:
                console.print(f"  [red]Failed:[/red] {dest.name} — {e}")
                return False
    return False


def _target_files(vtype: str) -> list[tuple[int, int]]:
    start, end = DOWNLOAD_RANGE[vtype]
    return month_range(start, end)


def download_zones(console: Console) -> None:
    dest = RAW_DIR / "taxi_zone_lookup.csv"
    if dest.exists():
        console.print(f"  [dim]Already downloaded:[/dim] taxi_zone_lookup.csv")
        return
    console.print("  Downloading taxi_zone_lookup.csv …")
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    r = requests.get(ZONES_CSV, timeout=30)
    r.raise_for_status()
    dest.write_bytes(r.content)
    console.print(f"  [green]✓[/green] taxi_zone_lookup.csv")


def download_type(vtype: str, console: Console, force: bool = False) -> None:
    targets = _target_files(vtype)
    label = VEHICLE_LABELS[vtype]
    console.rule(f"[bold]{label}[/bold]")
    downloaded = skipped = failed = not_released = 0

    pending = []
    for year, month in targets:
        fname = parquet_filename(vtype, year, month)
        dest  = parquet_path(vtype, year, month)
        url   = f"{BASE_URL}/{FILE_PREFIX[vtype]}_{year}-{month:02d}.parquet"
        if dest.exists() and dest.stat().st_size > 0 and not force:
            console.print(f"  [dim]Skip (exists):[/dim] {fname}")
            skipped += 1
        else:
            pending.append((year, month, fname, dest, url))

    if pending:
        with Progress(
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            DownloadColumn(),
            TransferSpeedColumn(),
            TimeRemainingColumn(),
            console=console,
            transient=True,
        ) as progress:
            task = progress.add_task("  Starting…", total=None)
            for year, month, fname, dest, url in pending:
                ok = _download_file(url, dest, console, progress=progress, task=task)
                if ok:
                    console.print(f"  [green]✓[/green] {fname}  ({dest.stat().st_size / 1e6:.1f} MB)")
                    downloaded += 1
                else:
                    not_released += 1

    console.print(
        f"\n  Downloaded: [green]{downloaded}[/green]  "
        f"Skipped: [dim]{skipped}[/dim]  "
        f"Not released: [yellow]{not_released}[/yellow]  "
        f"Failed: [red]{failed}[/red]"
    )


def download_all(console: Console, force: bool = False) -> None:
    download_zones(console)
    for vtype in VEHICLE_TYPES:
        download_type(vtype, console, force=force)


# ── Status display ─────────────────────────────────────────────────────────────

def _file_status(vtype: str) -> dict[tuple[int, int], dict]:
    """Return {(year, month): {exists, size_mb, row_count}} for all targets."""
    targets  = _target_files(vtype)
    statuses = {}

    # Row counts from import_log (if DB exists)
    row_counts: dict[str, int] = {}
    if DB_PATH.exists():
        try:
            conn = get_connection()
            rows = conn.execute(
                "SELECT filename, row_count FROM import_log WHERE vehicle_type = ?", [vtype]
            ).fetchall()
            conn.close()
            row_counts = {r[0]: r[1] for r in rows}
        except Exception:
            pass

    for year, month in targets:
        path  = parquet_path(vtype, year, month)
        fname = parquet_filename(vtype, year, month)
        exists    = path.exists() and path.stat().st_size > 0
        size_mb   = path.stat().st_size / 1e6 if exists else 0.0
        row_count = row_counts.get(fname)
        statuses[(year, month)] = {
            "exists":    exists,
            "size_mb":   size_mb,
            "row_count": row_count,
        }
    return statuses


def _fmt_rows(n: int | None) -> str:
    if n is None:
        return "  —  "
    if n >= 1_000_000:
        return f"{n/1e6:.2f}M"
    if n >= 1_000:
        return f"{n/1e3:.1f}K"
    return str(n)


def show_status(console: Console) -> None:
    """Print download + import status grids for all vehicle types."""
    grand_total_files = 0
    grand_total_mb    = 0.0

    for vtype in VEHICLE_TYPES:
        label    = VEHICLE_LABELS[vtype]
        targets  = _target_files(vtype)
        statuses = _file_status(vtype)

        years = sorted({y for y, _ in targets})

        # ── Download status grid ──────────────────────────────────────────
        console.print()
        console.rule(f"[bold cyan]{label}  ({vtype})[/bold cyan]")

        tbl = Table(box=box.SIMPLE, show_header=True, header_style="bold")
        tbl.add_column("Year", style="bold", justify="right")
        for m in range(1, 13):
            tbl.add_column(f"{m:02d}", justify="center", width=4)
        tbl.add_column("Size", justify="right")

        total_files = 0
        total_mb    = 0.0
        downloaded_min = downloaded_max = None

        for year in years:
            row_cells = [str(year)]
            year_mb   = 0.0
            for month in range(1, 13):
                key = (year, month)
                if key not in statuses:
                    row_cells.append("[dim]·[/dim]")
                    continue
                s = statuses[key]
                if s["exists"]:
                    ym = (year, month)
                    if downloaded_min is None or ym < downloaded_min:
                        downloaded_min = ym
                    if downloaded_max is None or ym > downloaded_max:
                        downloaded_max = ym
                    # ● green=imported, yellow=downloaded-only
                    if s["row_count"] is not None:
                        row_cells.append("[green]●[/green]")
                    else:
                        row_cells.append("[yellow]●[/yellow]")
                    year_mb   += s["size_mb"]
                    total_files += 1
                    total_mb    += s["size_mb"]
                else:
                    row_cells.append("[dim]·[/dim]")

            row_cells.append(f"{year_mb:,.0f} MB" if year_mb else "")
            tbl.add_row(*row_cells)

        console.print(tbl)

        dl_range = (
            f"{downloaded_min[0]}-{downloaded_min[1]:02d} → "
            f"{downloaded_max[0]}-{downloaded_max[1]:02d}"
            if downloaded_min else "none"
        )
        avail = f"{TLC_AVAILABLE_FROM[vtype]} → {TLC_AVAILABLE_TO[vtype]}"
        console.print(
            f"  [bold]{total_files}[/bold] files, [bold]{total_mb:,.1f}[/bold] MB"
            f"  |  Downloaded: {dl_range}"
            f"  |  Available: {avail}"
        )

        # ── Row count grid ────────────────────────────────────────────────
        console.print()
        tbl2 = Table(box=box.SIMPLE, show_header=True, header_style="bold dim")
        tbl2.add_column("Year", style="dim", justify="right")
        for m in range(1, 13):
            tbl2.add_column(f"{m:02d}", justify="center", width=7)
        tbl2.add_column("Total Rows", justify="right")

        imported_count = 0
        imported_rows  = 0
        not_imported   = 0

        for year in years:
            row_cells  = [str(year)]
            year_rows  = 0
            for month in range(1, 13):
                key = (year, month)
                if key not in statuses:
                    row_cells.append("[dim] · [/dim]")
                    continue
                s = statuses[key]
                if not s["exists"]:
                    row_cells.append("[dim] · [/dim]")
                elif s["row_count"] is not None:
                    row_cells.append(f"[green]{_fmt_rows(s['row_count'])}[/green]")
                    year_rows     += s["row_count"]
                    imported_count += 1
                    imported_rows  += s["row_count"]
                else:
                    row_cells.append("[yellow] ○ [/yellow]")
                    not_imported  += 1
            row_cells.append(f"{year_rows/1e6:.1f}M" if year_rows else "")
            tbl2.add_row(*row_cells)

        console.print(tbl2)
        console.print(
            f"  [green]●[/green] imported  [yellow]○[/yellow] downloaded not imported  [dim]·[/dim] not downloaded"
        )
        console.print(
            f"  Imported: [green]{imported_count}[/green] files, "
            f"[green]{imported_rows/1e6:.1f}M[/green] rows  |  "
            f"Not imported: [yellow]{not_imported}[/yellow]"
        )

        grand_total_files += total_files
        grand_total_mb    += total_mb

    console.print()
    console.rule()
    console.print(
        f"  [bold]Total: {grand_total_files} files, {grand_total_mb:,.1f} MB[/bold]"
    )
