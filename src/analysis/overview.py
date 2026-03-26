import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
from rich.console import Console
from rich.table import Table
from rich import box

from src.db import get_connection
from src.config import FIGURES_DIR
from src.analysis.colors import COLORS as _C

# Fixed display order
_ORDER   = ["yellow", "green", "fhv", "hvfhv"]
_DISPLAY = ["Yellow Taxi", "Green Taxi", "FHV", "HVFHV"]
_COLORS  = [_C["yellow"], _C["green"], _C["fhv"], _C["hvfhv"]]


def _fmt_short(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


def run(console: Console) -> None:
    console.rule("[bold]Dataset Overview[/bold]")
    conn = get_connection()

    rows = conn.execute("""
        SELECT
            vehicle_type,
            COUNT(*)                               AS total,
            COUNT(*) FILTER (WHERE NOT is_invalid) AS valid,
            COUNT(*) FILTER (WHERE is_invalid)     AS invalid
        FROM trips
        GROUP BY vehicle_type
        ORDER BY total DESC
    """).fetchall()
    conn.close()

    if not rows:
        console.print("[yellow]No data found. Please import data first.[/yellow]")
        return

    # Terminal table
    tbl = Table(box=box.SIMPLE, header_style="bold")
    tbl.add_column("Vehicle Type", style="cyan")
    tbl.add_column("Total Records",  justify="right")
    tbl.add_column("Valid Records",  justify="right")
    tbl.add_column("Invalid Records", justify="right")
    tbl.add_column("Retention", justify="right")

    grand_total = grand_valid = 0
    data = {}
    for vtype, total, valid, invalid in rows:
        pct = valid / total * 100 if total else 0
        grand_total += total
        grand_valid += valid
        data[vtype] = {"total": total, "valid": valid, "invalid": invalid}
        tbl.add_row(
            vtype.upper(),
            f"{total:,}", f"[green]{valid:,}[/green]",
            f"[red]{invalid:,}[/red]", f"{pct:.1f}%",
        )
    tbl.add_section()
    tbl.add_row(
        "[bold]Total[/bold]",
        f"[bold]{grand_total:,}[/bold]",
        f"[bold green]{grand_valid:,}[/bold green]",
        f"[bold red]{grand_total - grand_valid:,}[/bold red]",
        f"[bold]{grand_valid/grand_total*100:.1f}%[/bold]",
    )
    console.print(tbl)

    # Figure: side-by-side bar + pie  — fixed order: Yellow, Green, FHV, HVFHV
    totals_ord = [data[v]["total"] for v in _ORDER]
    valids_ord = [data[v]["valid"] for v in _ORDER]
    total_valid = sum(valids_ord)
    percentages  = [v / total_valid * 100 for v in valids_ord]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 7))
    fig.suptitle("Dataset Overview Distribution", fontsize=16, fontweight="bold")

    # --- Bar chart ---
    x = np.arange(len(_ORDER))
    w = 0.35
    bars1 = ax1.bar(x - w/2, totals_ord, w, label="Total Records", color=_COLORS, alpha=0.6)
    bars2 = ax1.bar(x + w/2, valids_ord, w, label="Valid Records",  color=_COLORS, alpha=1.0)
    for bars in [bars1, bars2]:
        for bar in bars:
            h = bar.get_height()
            if h > 0:
                ax1.text(
                    bar.get_x() + bar.get_width() / 2, h,
                    _fmt_short(int(h)),
                    ha="center", va="bottom", fontsize=9,
                )
    ax1.set_xticks(x)
    ax1.set_xticklabels(_DISPLAY, fontsize=10)
    ax1.set_xlabel("Service Type", fontsize=12)
    ax1.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: _fmt_short(int(v))))
    ax1.set_ylabel("Record Count", fontsize=12)
    ax1.legend(fontsize=10)
    ax1.set_title("Total vs Valid Records by Service Type", fontsize=13)
    ax1.grid(axis="y", alpha=0.3)

    # --- Pie chart ---
    explode = (0.05, 0.05, 0.05, 0.1)
    wedges, texts, autotexts = ax2.pie(
        valids_ord,
        labels=_DISPLAY,
        autopct=lambda pct: f"{pct:.1f}%" if pct > 1 else "",
        startangle=90,
        colors=_COLORS,
        explode=explode,
        textprops={"fontsize": 10},
    )
    for at in autotexts:
        at.set_color("white")
        at.set_fontweight("bold")
        at.set_fontsize(11)
    ax2.set_title("Valid Records Distribution (%)", fontsize=13)
    legend_labels = [
        f"{svc}: {cnt:,} ({pct:.1f}%)"
        for svc, cnt, pct in zip(_DISPLAY, valids_ord, percentages)
    ]
    ax2.legend(legend_labels, loc="center left",
               bbox_to_anchor=(1, 0, 0.5, 1), fontsize=9)

    plt.tight_layout()
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    out = FIGURES_DIR / "dataset_overview_distribution.png"
    fig.savefig(out, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    console.print(f"\n[green]Saved:[/green] {out}")
