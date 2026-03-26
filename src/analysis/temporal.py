import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np
import seaborn as sns
import pandas as pd
from rich.console import Console
from rich.table import Table
from rich import box

from src.db import get_connection
from src.config import FIGURES_DIR
from src.analysis.colors import COLORS
SEASONS = {"Spring": (3,4,5), "Summer": (6,7,8), "Fall": (9,10,11), "Winter": (12,1,2)}
DOW_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _season_case() -> str:
    return """CASE
        WHEN source_month IN (3,4,5)   THEN 'Spring'
        WHEN source_month IN (6,7,8)   THEN 'Summer'
        WHEN source_month IN (9,10,11) THEN 'Fall'
        ELSE 'Winter'
    END"""


def _ensure():
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)


def run_hourly(console: Console, conn=None) -> None:
    console.rule("[bold]3.1 Hourly Trip Patterns[/bold]")
    _close = conn is None
    if _close:
        conn = get_connection()
    df = conn.execute("""
        SELECT vehicle_type, HOUR(pickup_datetime) AS hour, COUNT(*) AS n
        FROM cleaned_trips
        GROUP BY vehicle_type, hour
        ORDER BY vehicle_type, hour
    """).df()
    if _close:
        conn.close()

    # Normalize to % of each type's daily total
    df["pct"] = df.groupby("vehicle_type")["n"].transform(lambda x: x / x.sum() * 100)

    _ensure()
    fig, ax = plt.subplots(figsize=(12, 5))
    for vtype, color in COLORS.items():
        d = df[df.vehicle_type == vtype]
        if d.empty:
            continue
        ax.plot(d["hour"], d["pct"], label=vtype.upper(), color=color, linewidth=2, marker="o", markersize=3)
        # Annotate peak hour
        peak = d.loc[d["pct"].idxmax()]
        ax.annotate(f"{peak['pct']:.1f}%",
                    xy=(peak["hour"], peak["pct"]),
                    xytext=(4, 3), textcoords="offset points",
                    fontsize=7, color=color, fontweight="bold")
    # Shade rush hours
    ax.axvspan(7, 9,  alpha=0.08, color="blue",  label="AM Rush (07–09)")
    ax.axvspan(17, 19, alpha=0.08, color="orange", label="PM Rush (17–19)")
    ax.set_xlabel("Hour of Day")
    ax.set_ylabel("% of Daily Trips")
    ax.set_title("Hourly Trip Distribution by Vehicle Type (Normalized)")
    ax.set_xticks(range(24))
    ax.legend(ncol=3)
    ax.grid(alpha=0.3)
    plt.tight_layout()
    out = FIGURES_DIR / "hourly_trip_patterns.png"
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    console.print(f"[green]Saved:[/green] {out}")

    # Summary table
    tbl = Table(box=box.SIMPLE, header_style="bold", title="Peak Hour by Vehicle Type")
    tbl.add_column("Vehicle", style="cyan")
    tbl.add_column("Peak Hour", justify="right")
    tbl.add_column("Peak %",   justify="right")
    tbl.add_column("AM Rush (07–09) %", justify="right")
    tbl.add_column("PM Rush (17–19) %", justify="right")
    tbl.add_column("Late Night (22–03) %", justify="right")
    for vtype in ["yellow","green","fhv","hvfhv"]:
        d = df[df.vehicle_type == vtype]
        if d.empty:
            continue
        peak_hour = int(d.loc[d.pct.idxmax(), "hour"])
        peak_pct  = d.pct.max()
        am = d[d.hour.between(7, 9)]["pct"].sum()
        pm = d[d.hour.between(17, 19)]["pct"].sum()
        ln = d[d.hour.isin([22,23,0,1,2,3])]["pct"].sum()
        tbl.add_row(vtype.upper(), f"{peak_hour:02d}:00",
                    f"{peak_pct:.2f}%", f"{am:.1f}%", f"{pm:.1f}%", f"{ln:.1f}%")
    console.print(tbl)


def run_dow(console: Console, conn=None) -> None:
    console.rule("[bold]3.2 Day-of-Week Patterns[/bold]")
    _close = conn is None
    if _close:
        conn = get_connection()
    df = conn.execute("""
        SELECT vehicle_type,
               ISODOW(pickup_datetime) AS dow,
               COUNT(*) AS n
        FROM cleaned_trips
        GROUP BY vehicle_type, dow
        ORDER BY vehicle_type, dow
    """).df()
    if _close:
        conn.close()

    df["pct"] = df.groupby("vehicle_type")["n"].transform(lambda x: x / x.sum() * 100)

    _ensure()
    vtypes = [v for v in ["yellow","green","fhv","hvfhv"] if v in df.vehicle_type.values]
    x = np.arange(7)
    width = 0.2
    fig, ax = plt.subplots(figsize=(12, 5))
    for i, vtype in enumerate(vtypes):
        d = df[df.vehicle_type == vtype].sort_values("dow")
        bars = ax.bar(x + i * width, d["pct"], width, label=vtype.upper(), color=COLORS[vtype], alpha=0.85)
        ax.bar_label(bars, labels=[f"{v:.1f}%" for v in d["pct"]], fontsize=6, padding=2, rotation=90)
    ax.axvspan(4.6, 6.8, alpha=0.07, color="gray")   # shade weekend
    ax.set_xticks(x + width * 1.5)
    ax.set_xticklabels(DOW_LABELS)
    ax.set_ylabel("% of Weekly Trips")
    ax.set_title("Day-of-Week Trip Distribution (Normalized)")
    ax.legend()
    ax.grid(axis="y", alpha=0.3)
    plt.tight_layout()
    out = FIGURES_DIR / "dow_trip_patterns.png"
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    console.print(f"[green]Saved:[/green] {out}")


def run_monthly_seasonal(console: Console, conn=None) -> None:
    console.rule("[bold]3.3 Monthly & Seasonal Trends[/bold]")
    _close = conn is None
    if _close:
        conn = get_connection()

    monthly = conn.execute("""
        SELECT vehicle_type, source_year AS year, source_month AS month, COUNT(*) AS n
        FROM cleaned_trips
        GROUP BY vehicle_type, year, month
        ORDER BY vehicle_type, year, month
    """).df()

    seasonal = conn.execute(f"""
        SELECT vehicle_type, source_year AS year, {_season_case()} AS season, COUNT(*) AS n
        FROM cleaned_trips
        GROUP BY vehicle_type, year, season
    """).df()

    if _close:
        conn.close()

    seasonal["pct"] = seasonal.groupby(["vehicle_type","year"])["n"].transform(lambda x: x/x.sum()*100)

    _ensure()
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 5))
    fig.suptitle("Monthly & Seasonal Trip Trends", fontweight="bold")

    # Left: monthly absolute for yellow & hvfhv
    for vtype, color in [("yellow", COLORS["yellow"]), ("hvfhv", COLORS["hvfhv"])]:
        d = monthly[monthly.vehicle_type == vtype].copy()
        d["date"] = pd.to_datetime(d[["year","month"]].assign(day=1))
        ax1.plot(d["date"], d["n"]/1e6, label=vtype.upper(), color=color, linewidth=1.8, marker=".")
    ax1.set_xlabel("Month")
    ax1.set_ylabel("Trips (millions)")
    ax1.set_title("Monthly Trip Volume (Yellow & HVFHV)")
    ax1.legend()
    ax1.grid(alpha=0.3)

    # Right: seasonal % by year, all types
    season_order = ["Spring","Summer","Fall","Winter"]
    s_colors = {"Spring":"#66BB6A","Summer":"#FFA726","Fall":"#EF5350","Winter":"#42A5F5"}
    vtypes = [v for v in ["yellow","green","fhv","hvfhv"] if v in seasonal.vehicle_type.values]
    years  = sorted(seasonal["year"].unique())
    x = np.arange(len(vtypes))
    width = 0.2

    for j, year in enumerate(years):
        for i, vtype in enumerate(vtypes):
            d = seasonal[(seasonal.vehicle_type == vtype) & (seasonal.year == year)]
            bottom = 0
            for season in season_order:
                row = d[d.season == season]
                val = row["pct"].values[0] if not row.empty else 0
                ax2.bar(x[i] + j*width, val, width, bottom=bottom,
                        color=s_colors[season], alpha=0.8 - j*0.2)
                bottom += val

    ax2.set_xticks(x + width)
    ax2.set_xticklabels([v.upper() for v in vtypes])
    ax2.set_ylabel("% of Annual Trips")
    ax2.set_title("Seasonal Distribution by Year")
    legend_patches = [mpatches.Patch(color=s_colors[s], label=s) for s in season_order]
    ax2.legend(handles=legend_patches, loc="upper right")
    ax2.grid(axis="y", alpha=0.3)

    plt.tight_layout()
    out = FIGURES_DIR / "monthly_seasonal_trends.png"
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    console.print(f"[green]Saved:[/green] {out}")


def run_spatio_seasonal(vtype: str, console: Console, conn=None) -> None:
    label = vtype.upper()
    console.rule(f"[bold]3.{'5' if vtype=='yellow' else '6'} Spatiotemporal-Seasonal Heatmap ({label})[/bold]")
    table = "yellow_trips" if vtype == "yellow" else "hvfhv_trips"
    _close = conn is None
    if _close:
        conn = get_connection()

    df = conn.execute(f"""
        SELECT
            HOUR(t.pickup_datetime)                   AS hour,
            z.borough,
            {_season_case().replace('source_month','t.source_month')} AS season,
            COUNT(*)                                  AS n
        FROM {table} t
        JOIN taxi_zones z ON t.pu_location_id = z.location_id
        WHERE t.is_invalid = FALSE AND z.borough IS NOT NULL
        GROUP BY hour, z.borough, season
    """).df()

    if _close:
        conn.close()

    if df.empty:
        console.print("[yellow]No data (taxi_zones may not be loaded).[/yellow]")
        return

    boroughs = sorted(df["borough"].unique())
    seasons  = ["Spring","Summer","Fall","Winter"]
    cmap     = "YlOrRd" if vtype == "yellow" else "Blues"

    _ensure()
    fig, axes = plt.subplots(1, 4, figsize=(20, 5), sharey=True)
    fig.suptitle(f"{label} — Hourly Pickup Share by Borough & Season", fontweight="bold")

    vmax = 0
    pivots = {}
    for season in seasons:
        d = df[df.season == season].copy()
        d["pct"] = d.groupby("borough")["n"].transform(lambda x: x / x.sum() * 100)
        pivot = d.pivot_table(index="borough", columns="hour", values="pct", fill_value=0)
        pivot = pivot.reindex(columns=range(24), fill_value=0)
        pivot = pivot.reindex(boroughs, fill_value=0)
        pivots[season] = pivot
        vmax = max(vmax, pivot.values.max())

    for ax, season in zip(axes, seasons):
        sns.heatmap(
            pivots[season], ax=ax, cmap=cmap,
            vmin=0, vmax=vmax, cbar=(season == "Winter"),
            xticklabels=4, yticklabels=True,
        )
        ax.set_title(season)
        ax.set_xlabel("Hour")
        ax.set_ylabel("")

    plt.tight_layout()
    fname = "spatio_seasonal_heatmap.png" if vtype == "yellow" else "hvfhv_spatio_seasonal_heatmap.png"
    out = FIGURES_DIR / fname
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    console.print(f"[green]Saved:[/green] {out}")


def run_yoy(console: Console, conn=None) -> None:
    console.rule("[bold]3.7 Seasonal Year-over-Year Volume[/bold]")
    _close = conn is None
    if _close:
        conn = get_connection()
    df = conn.execute(f"""
        SELECT vehicle_type, source_year AS year, {_season_case()} AS season, COUNT(*) AS n
        FROM cleaned_trips
        WHERE vehicle_type IN ('yellow','hvfhv')
        GROUP BY vehicle_type, year, season
        ORDER BY vehicle_type, year, season
    """).df()
    if _close:
        conn.close()

    _ensure()
    season_order = ["Spring","Summer","Fall","Winter"]
    s_colors     = {"Spring":"#20BF6B","Summer":"#F7B731","Fall":"#FA8231","Winter":"#4B7BEC"}
    years        = sorted(df["year"].unique())

    fig, axes = plt.subplots(1, 2, figsize=(14, 5))
    fig.suptitle("Seasonal Trip Volume Year-over-Year", fontweight="bold")

    for ax, vtype, title in [
        (axes[0], "yellow", "Yellow Taxi"),
        (axes[1], "hvfhv",  "HVFHV (Uber/Lyft)"),
    ]:
        d = df[df.vehicle_type == vtype]
        x = np.arange(len(season_order))
        w = 0.25
        for j, year in enumerate(years):
            vals = []
            for season in season_order:
                row = d[(d.year == year) & (d.season == season)]
                vals.append(row["n"].values[0] / 1e6 if not row.empty else 0)
            alphas = [0.5, 0.7, 0.9, 1.0]
            bars = ax.bar(x + j * w, vals, w, label=str(year),
                          color=[s_colors[s] for s in season_order], alpha=alphas[min(j, 3)])
            ax.bar_label(bars, labels=[f"{v:.1f}M" if v > 0 else "" for v in vals],
                         fontsize=6, padding=2, rotation=90)
        ax.set_xticks(x + w)
        ax.set_xticklabels(season_order)
        ax.set_ylabel("Trips (millions)")
        ax.set_title(title)
        ax.legend(title="Year")
        ax.grid(axis="y", alpha=0.3)

    plt.tight_layout()
    out = FIGURES_DIR / "seasonal_yoy_volume.png"
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    console.print(f"[green]Saved:[/green] {out}")


def run_peak_summary(console: Console, conn=None) -> None:
    console.rule("[bold]3.4 Peak vs Off-Peak Summary[/bold]")
    _close = conn is None
    if _close:
        conn = get_connection()
    hourly = conn.execute("""
        SELECT vehicle_type, HOUR(pickup_datetime) AS hour, COUNT(*) AS n
        FROM cleaned_trips GROUP BY vehicle_type, hour
    """).df()
    dow = conn.execute("""
        SELECT vehicle_type, ISODOW(pickup_datetime) AS dow, COUNT(*) AS n
        FROM cleaned_trips GROUP BY vehicle_type, dow
    """).df()
    if _close:
        conn.close()

    tbl = Table(box=box.SIMPLE, header_style="bold", title="Peak/Off-Peak Summary")
    tbl.add_column("Metric", style="cyan", width=28)
    for v in ["yellow","green","fhv","hvfhv"]:
        tbl.add_column(v.upper(), justify="right")

    summary = {}
    for vtype in ["yellow","green","fhv","hvfhv"]:
        h = hourly[hourly.vehicle_type == vtype].copy()
        d = dow[dow.vehicle_type == vtype].copy()
        if h.empty:
            summary[vtype] = None
            continue
        h["pct"] = h["n"] / h["n"].sum() * 100
        d["pct"] = d["n"] / d["n"].sum() * 100
        summary[vtype] = {
            "peak_hour": f"{int(h.loc[h.pct.idxmax(),'hour']):02d}:00",
            "peak_pct":  f"{h.pct.max():.2f}%",
            "am_rush":   f"{h[h.hour.between(7,9)]['pct'].sum():.1f}%",
            "pm_rush":   f"{h[h.hour.between(17,19)]['pct'].sum():.1f}%",
            "late_night":f"{h[h.hour.isin([22,23,0,1,2,3])]['pct'].sum():.1f}%",
            "weekend":   f"{d[d.dow.isin([6,7])]['pct'].sum():.1f}%",
            "p2t_ratio": f"{h.pct.max()/max(h.pct.min(),0.001):.1f}x",
        }

    row_labels = [
        ("Peak hour",           "peak_hour"),
        ("Peak hour share",     "peak_pct"),
        ("AM rush (07–09)",     "am_rush"),
        ("PM rush (17–19)",     "pm_rush"),
        ("Late night (22–03)",  "late_night"),
        ("Weekend share",       "weekend"),
        ("Peak-to-trough ratio","p2t_ratio"),
    ]
    for label, key in row_labels:
        vals = []
        for v in ["yellow","green","fhv","hvfhv"]:
            s = summary.get(v)
            vals.append(s[key] if s else "—")
        tbl.add_row(label, *vals)
    console.print(tbl)


def run_all(console: Console) -> None:
    conn = get_connection()
    run_hourly(console, conn)
    run_dow(console, conn)
    run_monthly_seasonal(console, conn)
    run_peak_summary(console, conn)
    run_spatio_seasonal("yellow", console, conn)
    run_spatio_seasonal("hvfhv", console, conn)
    run_yoy(console, conn)
    conn.close()
