import matplotlib.pyplot as plt
import matplotlib.colors as mcolors
import matplotlib.ticker as mticker
import numpy as np
import geopandas as gpd
import seaborn as sns
from pathlib import Path
from rich.console import Console
from rich.table import Table
from rich import box

from src.db import get_connection
from src.config import FIGURES_DIR, ROOT
from src.analysis.colors import COLORS as SERVICE_COLORS

SHAPEFILE_PATH = ROOT / "docs" / "references" / "taxi_zones" / "taxi_zones.shp"

BOROUGH_COLORS = {
    "Manhattan": "#E74C3C",
    "Brooklyn":  "#3498DB",
    "Queens":    "#27AE60",
    "Bronx":     "#F39C12",
    "Staten Island": "#9B59B6",
    "EWR":       "#95A5A6",
}


def _ensure():
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)


def run_borough_distribution(console: Console, conn=None) -> None:
    console.rule("[bold]4.1 Borough-Level Distribution[/bold]")
    _close = conn is None
    if _close:
        conn = get_connection()
    df = conn.execute("""
        SELECT
            t.vehicle_type,
            COALESCE(z.borough, 'No Location Data') AS borough,
            COUNT(*) AS n
        FROM cleaned_trips t
        LEFT JOIN taxi_zones z ON t.pu_location_id = z.location_id
        GROUP BY t.vehicle_type, borough
        ORDER BY t.vehicle_type, n DESC
    """).df()
    if _close:
        conn.close()

    df["pct"] = df.groupby("vehicle_type")["n"].transform(lambda x: x / x.sum() * 100)

    # Terminal table
    tbl = Table(box=box.SIMPLE, header_style="bold", title="Pickup Borough Distribution (%)")
    tbl.add_column("Borough", style="cyan")
    vtypes = ["yellow","green","fhv","hvfhv"]
    for v in vtypes:
        tbl.add_column(v.upper(), justify="right")
    boroughs = df["borough"].unique()
    for borough in boroughs:
        row = [borough]
        for v in vtypes:
            d = df[(df.vehicle_type == v) & (df.borough == borough)]
            row.append(f"{d['pct'].values[0]:.1f}%" if not d.empty else "—")
        tbl.add_row(*row)
    console.print(tbl)

    # Stacked bar chart
    _ensure()
    borough_list = [b for b in BOROUGH_COLORS if b in boroughs] + \
                   [b for b in boroughs if b not in BOROUGH_COLORS]
    vt_list = [v for v in vtypes if v in df.vehicle_type.values]

    fig, ax = plt.subplots(figsize=(10, 6))
    x = np.arange(len(vt_list))
    bottoms = np.zeros(len(vt_list))
    for borough in borough_list:
        vals = []
        for v in vt_list:
            d = df[(df.vehicle_type == v) & (df.borough == borough)]
            vals.append(d["pct"].values[0] if not d.empty else 0)
        color = BOROUGH_COLORS.get(borough, "#CCCCCC")
        bars = ax.bar(x, vals, bottom=bottoms, label=borough, color=color, alpha=0.85)
        # Annotate segments > 8%
        for xi, (val, bot) in enumerate(zip(vals, bottoms)):
            if val > 8:
                ax.text(xi, bot + val / 2, f"{val:.0f}%",
                        ha="center", va="center", fontsize=8, color="white", fontweight="bold")
        bottoms += np.array(vals)

    ax.set_xticks(x)
    ax.set_xticklabels([v.upper() for v in vt_list])
    ax.set_ylabel("% of Valid Pickups")
    ax.set_title("Pickup Borough Distribution by Vehicle Type")
    ax.legend(loc="upper right", bbox_to_anchor=(1.18, 1))
    ax.grid(axis="y", alpha=0.3)
    plt.tight_layout()
    out = FIGURES_DIR / "borough_distribution.png"
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    console.print(f"[green]Saved:[/green] {out}")


def run_top_pickup_zones(console: Console, conn=None) -> None:
    console.rule("[bold]4.2 Top Pickup Zones[/bold]")
    _close = conn is None
    if _close:
        conn = get_connection()
    df = conn.execute("""
        SELECT
            t.vehicle_type, z.zone, z.borough, COUNT(*) AS n
        FROM cleaned_trips t
        JOIN taxi_zones z ON t.pu_location_id = z.location_id
        GROUP BY t.vehicle_type, z.zone, z.borough
        QUALIFY ROW_NUMBER() OVER (PARTITION BY t.vehicle_type ORDER BY COUNT(*) DESC) <= 20
        ORDER BY t.vehicle_type, n DESC
    """).df()
    if _close:
        conn.close()

    # Terminal: top 10 for yellow and hvfhv
    for vtype in ["yellow","hvfhv"]:
        d = df[df.vehicle_type == vtype].head(10)
        tbl = Table(box=box.SIMPLE, header_style="bold", title=f"Top 10 Pickup Zones — {vtype.upper()}")
        tbl.add_column("Rank")
        tbl.add_column("Zone", style="cyan")
        tbl.add_column("Borough")
        tbl.add_column("Trips", justify="right")
        for i, row in enumerate(d.itertuples(), 1):
            tbl.add_row(str(i), row.zone, row.borough, f"{row.n:,}")
        console.print(tbl)

    # Figure: side-by-side top 15
    _ensure()
    fig, axes = plt.subplots(1, 2, figsize=(16, 8))
    fig.suptitle("Top 15 Pickup Zones — Yellow vs HVFHV", fontweight="bold")

    for ax, vtype, cmap_key in [(axes[0],"yellow","yellow"),(axes[1],"hvfhv","hvfhv")]:
        d = df[df.vehicle_type == vtype].head(15).iloc[::-1]
        colors = [BOROUGH_COLORS.get(b, "#CCCCCC") for b in d["borough"]]
        bars = ax.barh(d["zone"], d["n"] / 1e6, color=colors, alpha=0.85)
        ax.bar_label(bars, labels=[f"{v/1e6:.2f}M" for v in d["n"]], padding=3, fontsize=8)
        ax.set_xlabel("Trips (millions)")
        ax.set_title(vtype.upper())
        ax.grid(axis="x", alpha=0.3)
        # Borough legend
        seen = {}
        for b, c in zip(d["borough"], colors):
            if b not in seen:
                seen[b] = c
        patches = [plt.Rectangle((0,0),1,1, color=c, label=b) for b, c in seen.items()]
        ax.legend(handles=patches, loc="lower right", fontsize=8)

    plt.tight_layout()
    out = FIGURES_DIR / "top_zones_comparison.png"
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    console.print(f"[green]Saved:[/green] {out}")


def run_pickup_density_map(console: Console, conn=None) -> None:
    """4.2 Choropleth: pickup density per zone (Yellow + HVFHV), log scale."""
    console.rule("[bold]4.2b Pickup Density Map[/bold]")
    _close = conn is None
    if _close:
        conn = get_connection()

    df = conn.execute("""
        SELECT vehicle_type, pu_location_id AS location_id, COUNT(*) AS n
        FROM cleaned_trips
        WHERE vehicle_type IN ('yellow', 'hvfhv')
        GROUP BY vehicle_type, pu_location_id
    """).df()
    if _close:
        conn.close()

    gdf = gpd.read_file(SHAPEFILE_PATH)
    gdf = gdf.rename(columns={"LocationID": "location_id"})

    _ensure()
    fig, axes = plt.subplots(1, 2, figsize=(16, 9))
    fig.suptitle("Pickup Density by Zone (Log Scale)", fontweight="bold", fontsize=14)

    for ax, vtype, cmap in [(axes[0], "yellow", "YlOrBr"), (axes[1], "hvfhv", "Blues")]:
        vdf = df[df.vehicle_type == vtype][["location_id", "n"]]
        merged = gdf.merge(vdf, on="location_id", how="left")
        merged["n"] = merged["n"].fillna(0)
        # Log scale: log10(n+1) to handle zeros
        merged["log_n"] = np.log10(merged["n"] + 1)

        merged.plot(
            column="log_n", cmap=cmap, ax=ax,
            edgecolor="white", linewidth=0.3, legend=False,
        )
        # Colorbar
        vmin, vmax = 0, merged["log_n"].max()
        sm = plt.cm.ScalarMappable(cmap=cmap, norm=mcolors.Normalize(vmin=vmin, vmax=vmax))
        sm.set_array([])
        cbar = fig.colorbar(sm, ax=ax, shrink=0.7, pad=0.02)
        # Log-scale tick labels
        max_exp = int(np.ceil(vmax))
        ticks = list(range(0, max_exp + 1))
        cbar.set_ticks(ticks)
        cbar.set_ticklabels([f"$10^{{{t}}}$" if t > 0 else "0" for t in ticks])
        cbar.set_label("Trip Count")

        ax.set_title(vtype.upper(), fontsize=12)
        ax.set_axis_off()

    plt.tight_layout()
    out = FIGURES_DIR / "pickup_density_map.png"
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    console.print(f"[green]Saved:[/green] {out}")


def run_top_dropoff_zones(console: Console, conn=None) -> None:
    console.rule("[bold]4.3 Top Drop-off Zones[/bold]")
    _close = conn is None
    if _close:
        conn = get_connection()
    df = conn.execute("""
        SELECT
            t.vehicle_type, z.zone, z.borough, COUNT(*) AS n
        FROM cleaned_trips t
        JOIN taxi_zones z ON t.do_location_id = z.location_id
        GROUP BY t.vehicle_type, z.zone, z.borough
        QUALIFY ROW_NUMBER() OVER (PARTITION BY t.vehicle_type ORDER BY COUNT(*) DESC) <= 20
        ORDER BY t.vehicle_type, n DESC
    """).df()
    if _close:
        conn.close()

    _ensure()
    fig, axes = plt.subplots(1, 2, figsize=(16, 8))
    fig.suptitle("Top 20 Drop-off Zones — Yellow vs HVFHV", fontweight="bold")

    for ax, vtype in [(axes[0],"yellow"),(axes[1],"hvfhv")]:
        d = df[df.vehicle_type == vtype].head(20).iloc[::-1]
        colors = [BOROUGH_COLORS.get(b,"#CCCCCC") for b in d["borough"]]
        bars = ax.barh(d["zone"], d["n"] / 1e6, color=colors, alpha=0.85)
        ax.bar_label(bars, labels=[f"{v/1e6:.2f}M" for v in d["n"]], padding=3, fontsize=8)
        ax.set_xlabel("Trips (millions)")
        ax.set_title(vtype.upper())
        ax.grid(axis="x", alpha=0.3)

    plt.tight_layout()
    out = FIGURES_DIR / "dropoff_comparison.png"
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    console.print(f"[green]Saved:[/green] {out}")


def run_od_pairs(console: Console, conn=None) -> None:
    console.rule("[bold]4.4 Top Origin-Destination Pairs[/bold]")
    _close = conn is None
    if _close:
        conn = get_connection()

    _ensure()
    for vtype, fname, color in [
        ("yellow", "top_od_pairs.png",   SERVICE_COLORS["yellow"]),
        ("hvfhv",  "hvfhv_od_pairs.png", SERVICE_COLORS["hvfhv"]),
    ]:
        table = "yellow_trips" if vtype == "yellow" else "hvfhv_trips"
        df = conn.execute(f"""
            SELECT
                pu.zone || ' → ' || dz.zone AS od_pair,
                pu.borough AS origin_borough,
                COUNT(*) AS n
            FROM {table} t
            JOIN taxi_zones pu ON t.pu_location_id = pu.location_id
            JOIN taxi_zones dz ON t.do_location_id = dz.location_id
            WHERE t.is_invalid = FALSE
            GROUP BY od_pair, origin_borough
            ORDER BY n DESC
            LIMIT 15
        """).df()

        tbl = Table(box=box.SIMPLE, header_style="bold", title=f"Top 15 OD Pairs — {vtype.upper()}")
        tbl.add_column("Rank")
        tbl.add_column("Origin → Destination", style="cyan")
        tbl.add_column("Borough")
        tbl.add_column("Trips", justify="right")
        for i, row in enumerate(df.itertuples(), 1):
            tbl.add_row(str(i), row.od_pair, row.origin_borough, f"{row.n:,}")
        console.print(tbl)

        d = df.iloc[::-1]
        colors = [BOROUGH_COLORS.get(b,"#CCCCCC") for b in d["origin_borough"]]
        fig, ax = plt.subplots(figsize=(12, 7))
        bars = ax.barh(d["od_pair"], d["n"] / 1e6, color=colors, alpha=0.85)
        ax.bar_label(bars, labels=[f"{v/1e6:.2f}M" for v in d["n"]], padding=3, fontsize=8)
        ax.set_xlabel("Trips (millions)")
        ax.set_title(f"Top 15 OD Pairs — {vtype.upper()}")
        ax.grid(axis="x", alpha=0.3)
        plt.tight_layout()
        out = FIGURES_DIR / fname
        fig.savefig(out, dpi=150, bbox_inches="tight")
        plt.close(fig)
        console.print(f"[green]Saved:[/green] {out}")

    if _close:
        conn.close()


def run_green_spatial(console: Console, conn=None) -> None:
    console.rule("[bold]4.5 Green Taxi Spatial Patterns[/bold]")
    _close = conn is None
    if _close:
        conn = get_connection()
    df = conn.execute("""
        SELECT z.zone, z.borough, COUNT(*) AS n
        FROM green_trips t
        JOIN taxi_zones z ON t.pu_location_id = z.location_id
        WHERE t.is_invalid = FALSE
        GROUP BY z.zone, z.borough
        ORDER BY n DESC
        LIMIT 10
    """).df()
    if _close:
        conn.close()

    tbl = Table(box=box.SIMPLE, header_style="bold", title="Top 10 Green Taxi Pickup Zones")
    tbl.add_column("Rank")
    tbl.add_column("Zone", style="cyan")
    tbl.add_column("Borough")
    tbl.add_column("Trips", justify="right")
    for i, row in enumerate(df.itertuples(), 1):
        tbl.add_row(str(i), row.zone, row.borough, f"{row.n:,}")
    console.print(tbl)


def run_pareto(console: Console, conn=None) -> None:
    console.rule("[bold]4.6 Zone Concentration — Pareto Analysis[/bold]")
    _close = conn is None
    if _close:
        conn = get_connection()
    df = conn.execute("""
        SELECT z.zone, z.borough, COUNT(*) AS n
        FROM yellow_trips t
        JOIN taxi_zones z ON t.pu_location_id = z.location_id
        WHERE t.is_invalid = FALSE
        GROUP BY z.zone, z.borough
        ORDER BY n DESC
    """).df()
    if _close:
        conn.close()

    df["pct"]     = df["n"] / df["n"].sum() * 100
    df["cum_pct"] = df["pct"].cumsum()
    df["zone_rank_pct"] = np.arange(1, len(df)+1) / len(df) * 100

    threshold_80 = (df["cum_pct"] <= 80).sum()
    zone_pct_80  = df.iloc[threshold_80]["zone_rank_pct"]
    console.print(f"  80% of Yellow Taxi trips covered by top [bold]{threshold_80}[/bold] zones "
                  f"({zone_pct_80:.1f}% of all zones)")

    _ensure()
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 6))
    fig.suptitle("Yellow Taxi Zone Concentration — Pareto Analysis", fontweight="bold")

    # Lorenz curve
    ax1.plot(df["zone_rank_pct"], df["cum_pct"], color="#E74C3C", linewidth=2)
    ax1.plot([0,100],[0,100], "k--", linewidth=1, alpha=0.5, label="Perfect equality")
    ax1.axhline(80, color="red", linestyle=":", linewidth=1)
    ax1.axvline(zone_pct_80, color="red", linestyle=":", linewidth=1)
    ax1.text(zone_pct_80+1, 5, f"{zone_pct_80:.1f}% of zones", fontsize=9, color="red")
    ax1.set_xlabel("Cumulative % of Zones")
    ax1.set_ylabel("Cumulative % of Trips")
    ax1.set_title("Lorenz Curve")
    ax1.legend()
    ax1.grid(alpha=0.3)

    # Top 20 zones bar
    top20 = df.head(20).iloc[::-1]
    colors = [BOROUGH_COLORS.get(b,"#CCCCCC") for b in top20["borough"]]
    bars2 = ax2.barh(top20["zone"], top20["n"]/1e6, color=colors, alpha=0.85)
    ax2.bar_label(bars2, labels=[f"{v/1e6:.2f}M" for v in top20["n"]], padding=3, fontsize=8)
    ax2.set_xlabel("Trips (millions)")
    ax2.set_title("Top 20 Yellow Taxi Pickup Zones")
    ax2.grid(axis="x", alpha=0.3)

    plt.tight_layout()
    out = FIGURES_DIR / "pareto_zone_chart.png"
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    console.print(f"[green]Saved:[/green] {out}")


def run_od_imbalance(console: Console, conn=None) -> None:
    console.rule("[bold]4.7 Supply-Demand Imbalance[/bold]")
    _close = conn is None
    if _close:
        conn = get_connection()
    # Rewritten from CROSS JOIN to two aggregations — O(n) instead of O(n×265)
    df = conn.execute("""
        WITH pu AS (
            SELECT pu_location_id AS loc, COUNT(*) AS pickups
            FROM yellow_trips WHERE is_invalid = FALSE
            GROUP BY loc
        ),
        do_agg AS (
            SELECT do_location_id AS loc, COUNT(*) AS dropoffs
            FROM yellow_trips WHERE is_invalid = FALSE
            GROUP BY loc
        )
        SELECT
            z.zone, z.borough,
            COALESCE(pu.pickups,      0) AS pickups,
            COALESCE(do_agg.dropoffs, 0) AS dropoffs
        FROM taxi_zones z
        LEFT JOIN pu     ON z.location_id = pu.loc
        LEFT JOIN do_agg ON z.location_id = do_agg.loc
        WHERE COALESCE(pu.pickups, 0) + COALESCE(do_agg.dropoffs, 0) > 1000
    """).df()
    if _close:
        conn.close()

    df["ratio"] = df["pickups"] / df["dropoffs"].clip(lower=1)

    magnets   = df[df.ratio > 1.2].nlargest(10, "ratio")
    deadheads = df[df.ratio < 0.85].nsmallest(10, "ratio")

    _ensure()
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 6))
    fig.suptitle("Yellow Taxi Pickup/Drop-off Imbalance", fontweight="bold")

    for ax, data, title, color in [
        (ax1, magnets,   "Taxi Magnet Zones (Pickups >> Drop-offs)", "#E74C3C"),
        (ax2, deadheads, "Deadheading Zones (Drop-offs >> Pickups)", "#3498DB"),
    ]:
        d = data.iloc[::-1]
        ax.barh(d["zone"], d["ratio"], color=color, alpha=0.8)
        ax.set_xlabel("Pickup / Drop-off Ratio")
        ax.set_title(title)
        ax.axvline(1, color="black", linestyle="--", linewidth=0.8)
        ax.grid(axis="x", alpha=0.3)
        for i, (_, row) in enumerate(d.iterrows()):
            ax.text(row["ratio"] + 0.02, i, f"{row['ratio']:.2f}×", va="center", fontsize=8)

    plt.tight_layout()
    out = FIGURES_DIR / "od_imbalance_chart.png"
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    console.print(f"[green]Saved:[/green] {out}")


def run_all(console: Console) -> None:
    conn = get_connection()
    run_borough_distribution(console, conn)
    run_top_pickup_zones(console, conn)
    run_pickup_density_map(console, conn)
    run_top_dropoff_zones(console, conn)
    run_od_pairs(console, conn)
    run_green_spatial(console, conn)
    run_pareto(console, conn)
    run_od_imbalance(console, conn)
    conn.close()
