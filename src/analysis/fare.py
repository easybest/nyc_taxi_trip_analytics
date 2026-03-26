import matplotlib.pyplot as plt
import numpy as np
import seaborn as sns
from rich.console import Console
from rich.table import Table
from rich import box

from src.db import get_connection
from src.config import FIGURES_DIR
from src.analysis.colors import COLORS

SAMPLE = 200_000


def _ensure():
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)


def run_speed(console: Console, conn=None) -> None:
    console.rule("[bold]5.3 Speed Distribution[/bold]")
    _close = conn is None
    if _close:
        conn = get_connection()
    df = conn.execute(f"""
        SELECT vehicle_type,
               trip_distance / (DATEDIFF('minute', pickup_datetime, dropoff_datetime) / 60.0) AS speed_mph
        FROM cleaned_trips
        WHERE vehicle_type IN ('yellow','hvfhv')
          AND trip_distance > 0
          AND DATEDIFF('minute', pickup_datetime, dropoff_datetime) > 0
          AND trip_distance / (DATEDIFF('minute', pickup_datetime, dropoff_datetime) / 60.0) <= 100
        USING SAMPLE {SAMPLE}
    """).df()
    if _close:
        conn.close()

    _ensure()
    fig, ax = plt.subplots(figsize=(10, 5))
    for vtype, color in [("yellow", COLORS["yellow"]), ("hvfhv", COLORS["hvfhv"])]:
        d = df[df.vehicle_type == vtype]["speed_mph"].dropna()
        sns.kdeplot(d, ax=ax, label=vtype.upper(), color=color, fill=True, alpha=0.35)
        mean_val = d.mean()
        ax.axvline(mean_val, color=color, linestyle="--", linewidth=1, alpha=0.7)
        ax.text(mean_val + 0.3, 0.88, f"μ={mean_val:.1f} mph",
                transform=ax.get_xaxis_transform(), color=color, fontsize=8)
    ax.set_xlabel("Average Speed (mph)")
    ax.set_ylabel("Density")
    ax.set_title("Average Speed Distribution — Yellow vs HVFHV")
    ax.legend()
    ax.grid(alpha=0.3)
    plt.tight_layout()
    out = FIGURES_DIR / "speed_distribution.png"
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    console.print(f"[green]Saved:[/green] {out}")


def run_fare_distance_regression(console: Console, conn=None) -> None:
    console.rule("[bold]5.4 Fare-Distance Simple Regression[/bold]")
    _close = conn is None
    if _close:
        conn = get_connection()

    # OLS stats via SQL
    stats = conn.execute("""
        SELECT
            vehicle_type,
            COUNT(*) AS n,
            ROUND(CORR(trip_distance, fare_amount), 4)          AS pearson_r,
            ROUND(REGR_SLOPE(fare_amount, trip_distance), 4)     AS slope,
            ROUND(REGR_INTERCEPT(fare_amount, trip_distance), 4) AS intercept,
            ROUND(REGR_R2(fare_amount, trip_distance), 4)        AS r_squared
        FROM cleaned_trips
        WHERE vehicle_type IN ('yellow','green','hvfhv')
          AND trip_distance BETWEEN 0.1 AND 50
          AND fare_amount   BETWEEN 1   AND 200
        GROUP BY vehicle_type
    """).fetchall()

    tbl = Table(box=box.SIMPLE, header_style="bold", title="Fare ~ Distance OLS")
    tbl.add_column("Vehicle", style="cyan")
    tbl.add_column("N",        justify="right")
    tbl.add_column("Pearson r",justify="right")
    tbl.add_column("Slope ($/mi)", justify="right")
    tbl.add_column("Intercept ($)", justify="right")
    tbl.add_column("R²", justify="right")
    for row in stats:
        tbl.add_row(row[0].upper(), f"{row[1]:,}", str(row[2]), str(row[3]), str(row[4]), str(row[5]))
    console.print(tbl)

    # Scatter + regression line (sampled)
    sample = conn.execute(f"""
        SELECT vehicle_type, trip_distance, fare_amount
        FROM cleaned_trips
        WHERE vehicle_type IN ('yellow','green','hvfhv')
          AND trip_distance BETWEEN 0.1 AND 50
          AND fare_amount   BETWEEN 1   AND 200
        USING SAMPLE {SAMPLE}
    """).df()

    if _close:
        conn.close()

    _ensure()
    vtypes = [r[0] for r in stats]
    fig, axes = plt.subplots(1, len(vtypes), figsize=(6*len(vtypes), 5), sharey=True)
    if len(vtypes) == 1:
        axes = [axes]
    fig.suptitle("Fare vs Trip Distance — Simple Linear Regression", fontweight="bold")

    for ax, row in zip(axes, stats):
        vtype, n, r, slope, intercept, r2 = row
        d = sample[sample.vehicle_type == vtype]
        ax.scatter(d["trip_distance"], d["fare_amount"],
                   color=COLORS.get(vtype,"#888"), alpha=0.05, s=1, rasterized=True)
        x_line = np.linspace(0, 50, 200)
        ax.plot(x_line, slope * x_line + intercept, color="black", linewidth=1.5,
                label=f"y = {slope}x + {intercept}\nR² = {r2}")
        ax.set_xlabel("Trip Distance (mi)")
        ax.set_ylabel("Fare Amount ($)")
        ax.set_title(vtype.upper())
        ax.legend(fontsize=9)
        ax.grid(alpha=0.3)

    plt.tight_layout()
    out = FIGURES_DIR / "fare_distance_regression.png"
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    console.print(f"[green]Saved:[/green] {out}")


def run_fare_determinants(console: Console, conn=None) -> None:
    console.rule("[bold]5.5 Fare Determinants — Multivariate OLS[/bold]")
    _close = conn is None
    if _close:
        conn = get_connection()
    df = conn.execute("""
        SELECT
            fare_amount,
            trip_distance,
            DATEDIFF('minute', pickup_datetime, dropoff_datetime) AS duration_min,
            HOUR(pickup_datetime)    AS hour,
            ISODOW(pickup_datetime)  AS dow,
            COALESCE(z.borough, 'Unknown') AS borough,
            COALESCE(passenger_count, 1)   AS pax
        FROM yellow_trips t
        LEFT JOIN taxi_zones z ON t.pu_location_id = z.location_id
        WHERE t.is_invalid = FALSE
          AND ratecode_id = 1
          AND fare_amount  BETWEEN 3 AND 200
          AND trip_distance BETWEEN 0.1 AND 50
          AND DATEDIFF('minute', pickup_datetime, dropoff_datetime) BETWEEN 1 AND 120
          AND MOD(CAST(t.rowid AS INTEGER), 500) = 0
    """).df()
    if _close:
        conn.close()

    if df.empty:
        console.print("[yellow]Insufficient data for regression.[/yellow]")
        return

    # Encode features
    borough_dummies = {"Manhattan": 0, "Brooklyn": 1, "Queens": 2, "Bronx": 3, "Staten Island": 4}
    df["borough_enc"] = df["borough"].map(borough_dummies).fillna(0)

    features = ["trip_distance", "duration_min", "hour", "dow", "borough_enc", "pax"]
    X = df[features].values
    y = df["fare_amount"].values

    # Standardize
    X_mean, X_std = X.mean(axis=0), X.std(axis=0)
    X_std[X_std == 0] = 1
    X_scaled = (X - X_mean) / X_std

    # Add intercept
    X_aug = np.hstack([np.ones((len(X_scaled), 1)), X_scaled])
    coeffs, _, _, _ = np.linalg.lstsq(X_aug, y, rcond=None)
    y_pred = X_aug @ coeffs
    ss_res = ((y - y_pred) ** 2).sum()
    ss_tot = ((y - y.mean()) ** 2).sum()
    r2 = 1 - ss_res / ss_tot

    console.print(f"  N = {len(y):,}   R² = {r2:.4f}")

    tbl = Table(box=box.SIMPLE, header_style="bold", title="Fare Determinants (Yellow, Standard Rate)")
    tbl.add_column("Feature", style="cyan")
    tbl.add_column("Std. Coefficient", justify="right")
    for name, coef in zip(["(intercept)"] + features, coeffs):
        tbl.add_row(name, f"{coef:+.4f}")
    console.print(tbl)

    # Coefficient bar chart (excluding intercept)
    _ensure()
    named_coeffs = list(zip(features, coeffs[1:]))
    named_coeffs.sort(key=lambda x: abs(x[1]), reverse=True)
    labels, vals = zip(*named_coeffs)

    fig, ax = plt.subplots(figsize=(9, 5))
    colors_bar = ["#E74C3C" if v > 0 else "#3498DB" for v in vals]
    bars = ax.barh(labels, vals, color=colors_bar, alpha=0.85)
    ax.bar_label(bars, labels=[f"{v:+.3f}" for v in vals], padding=4, fontsize=9)
    ax.axvline(0, color="black", linewidth=0.8)
    ax.set_xlabel("Standardized Coefficient")
    ax.set_title(f"Yellow Taxi Fare Determinants (R² = {r2:.3f})")
    ax.grid(axis="x", alpha=0.3)
    plt.tight_layout()
    out = FIGURES_DIR / "fare_determinants_coefficients.png"
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    console.print(f"[green]Saved:[/green] {out}")


def run_fare_determinants_hvfhv(console: Console, conn=None) -> None:
    console.rule("[bold]5.5b Fare Determinants — HVFHV Multivariate OLS[/bold]")
    _close = conn is None
    if _close:
        conn = get_connection()
    df = conn.execute("""
        SELECT
            base_passenger_fare AS fare_amount,
            trip_miles          AS trip_distance,
            DATEDIFF('minute', pickup_datetime, dropoff_datetime) AS duration_min,
            HOUR(pickup_datetime)    AS hour,
            ISODOW(pickup_datetime)  AS dow,
            COALESCE(z.borough, 'Unknown') AS borough,
            CASE WHEN shared_request_flag THEN 1 ELSE 0 END AS shared_req
        FROM hvfhv_trips t
        LEFT JOIN taxi_zones z ON t.pu_location_id = z.location_id
        WHERE t.is_invalid = FALSE
          AND base_passenger_fare BETWEEN 3 AND 200
          AND trip_miles          BETWEEN 0.1 AND 50
          AND DATEDIFF('minute', pickup_datetime, dropoff_datetime) BETWEEN 1 AND 120
          AND MOD(CAST(t.rowid AS INTEGER), 3000) = 0
    """).df()
    if _close:
        conn.close()

    if df.empty:
        console.print("[yellow]Insufficient data for HVFHV regression.[/yellow]")
        return

    borough_dummies = {"Manhattan": 0, "Brooklyn": 1, "Queens": 2, "Bronx": 3, "Staten Island": 4}
    df["borough_enc"] = df["borough"].map(borough_dummies).fillna(0)

    features = ["trip_distance", "duration_min", "hour", "dow", "borough_enc", "shared_req"]
    X = df[features].values
    y = df["fare_amount"].values

    X_mean, X_std = X.mean(axis=0), X.std(axis=0)
    X_std[X_std == 0] = 1
    X_scaled = (X - X_mean) / X_std

    X_aug = np.hstack([np.ones((len(X_scaled), 1)), X_scaled])
    coeffs, _, _, _ = np.linalg.lstsq(X_aug, y, rcond=None)
    y_pred = X_aug @ coeffs
    ss_res = ((y - y_pred) ** 2).sum()
    ss_tot = ((y - y.mean()) ** 2).sum()
    r2 = 1 - ss_res / ss_tot
    rmse = np.sqrt(ss_res / len(y))
    mae = np.abs(y - y_pred).mean()

    console.print(f"  N = {len(y):,}   R² = {r2:.4f}   RMSE = ${rmse:.2f}   MAE = ${mae:.2f}")

    tbl = Table(box=box.SIMPLE, header_style="bold", title="Fare Determinants (HVFHV)")
    tbl.add_column("Feature", style="cyan")
    tbl.add_column("Std. Coefficient", justify="right")
    for name, coef in zip(["(intercept)"] + features, coeffs):
        tbl.add_row(name, f"{coef:+.4f}")
    console.print(tbl)

    # Coefficient bar chart
    _ensure()
    named_coeffs = list(zip(features, coeffs[1:]))
    named_coeffs.sort(key=lambda x: abs(x[1]), reverse=True)
    labels, vals = zip(*named_coeffs)

    fig, ax = plt.subplots(figsize=(9, 5))
    colors_bar = ["#E74C3C" if v > 0 else "#3498DB" for v in vals]
    bars = ax.barh(labels, vals, color=colors_bar, alpha=0.85)
    ax.bar_label(bars, labels=[f"{v:+.3f}" for v in vals], padding=4, fontsize=9)
    ax.axvline(0, color="black", linewidth=0.8)
    ax.set_xlabel("Standardized Coefficient")
    ax.set_title(f"HVFHV Fare Determinants (R² = {r2:.3f})")
    ax.grid(axis="x", alpha=0.3)
    plt.tight_layout()
    out = FIGURES_DIR / "fare_determinants_hvfhv.png"
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    console.print(f"[green]Saved:[/green] {out}")

    return {"features": features, "coeffs": coeffs[1:], "r2": r2, "n": len(y),
            "rmse": rmse, "mae": mae}


def run_fare_determinants_comparison(console: Console, conn=None) -> None:
    """Run both Yellow and HVFHV regressions and produce a side-by-side chart."""
    console.rule("[bold]5.5c Fare Determinants — Yellow vs HVFHV Comparison[/bold]")
    _close = conn is None
    if _close:
        conn = get_connection()

    # --- Yellow regression (same as run_fare_determinants) ---
    df_y = conn.execute("""
        SELECT
            fare_amount, trip_distance,
            DATEDIFF('minute', pickup_datetime, dropoff_datetime) AS duration_min,
            HOUR(pickup_datetime) AS hour, ISODOW(pickup_datetime) AS dow,
            COALESCE(z.borough, 'Unknown') AS borough,
            COALESCE(passenger_count, 1)   AS pax
        FROM yellow_trips t
        LEFT JOIN taxi_zones z ON t.pu_location_id = z.location_id
        WHERE t.is_invalid = FALSE AND ratecode_id = 1
          AND fare_amount  BETWEEN 3 AND 200
          AND trip_distance BETWEEN 0.1 AND 50
          AND DATEDIFF('minute', pickup_datetime, dropoff_datetime) BETWEEN 1 AND 120
          AND MOD(CAST(t.rowid AS INTEGER), 500) = 0
    """).df()

    # --- HVFHV regression ---
    df_h = conn.execute("""
        SELECT
            base_passenger_fare AS fare_amount, trip_miles AS trip_distance,
            DATEDIFF('minute', pickup_datetime, dropoff_datetime) AS duration_min,
            HOUR(pickup_datetime) AS hour, ISODOW(pickup_datetime) AS dow,
            COALESCE(z.borough, 'Unknown') AS borough
        FROM hvfhv_trips t
        LEFT JOIN taxi_zones z ON t.pu_location_id = z.location_id
        WHERE t.is_invalid = FALSE
          AND base_passenger_fare BETWEEN 3 AND 200
          AND trip_miles          BETWEEN 0.1 AND 50
          AND DATEDIFF('minute', pickup_datetime, dropoff_datetime) BETWEEN 1 AND 120
          AND MOD(CAST(t.rowid AS INTEGER), 3000) = 0
    """).df()

    if _close:
        conn.close()

    # Shared features for comparison (5 common features)
    borough_dummies = {"Manhattan": 0, "Brooklyn": 1, "Queens": 2, "Bronx": 3, "Staten Island": 4}
    common_features = ["trip_distance", "duration_min", "hour", "dow", "borough_enc"]

    results = {}
    for label, df, color in [("Yellow Taxi", df_y, COLORS["yellow"]),
                              ("HVFHV", df_h, COLORS["hvfhv"])]:
        if df.empty:
            continue
        df["borough_enc"] = df["borough"].map(borough_dummies).fillna(0)
        X = df[common_features].values
        y = df["fare_amount"].values
        X_mean, X_std = X.mean(axis=0), X.std(axis=0)
        X_std[X_std == 0] = 1
        X_scaled = (X - X_mean) / X_std
        X_aug = np.hstack([np.ones((len(X_scaled), 1)), X_scaled])
        coeffs, _, _, _ = np.linalg.lstsq(X_aug, y, rcond=None)
        y_pred = X_aug @ coeffs
        ss_res = ((y - y_pred) ** 2).sum()
        ss_tot = ((y - y.mean()) ** 2).sum()
        r2 = 1 - ss_res / ss_tot
        rmse = np.sqrt(ss_res / len(y))
        results[label] = {"coeffs": coeffs[1:], "r2": r2, "n": len(y),
                          "rmse": rmse, "color": color}

    if len(results) < 2:
        console.print("[yellow]Insufficient data for comparison.[/yellow]")
        return

    # Summary table
    tbl = Table(box=box.SIMPLE, header_style="bold",
                title="Fare Determinants — Yellow vs HVFHV (Common Features)")
    tbl.add_column("Feature", style="cyan")
    tbl.add_column("Yellow Std. Coeff", justify="right")
    tbl.add_column("HVFHV Std. Coeff", justify="right")
    feature_labels = ["trip_distance", "duration_min", "hour", "dow", "borough"]
    for i, feat in enumerate(feature_labels):
        yc = results["Yellow Taxi"]["coeffs"][i]
        hc = results["HVFHV"]["coeffs"][i]
        tbl.add_row(feat, f"{yc:+.4f}", f"{hc:+.4f}")
    tbl.add_section()
    tbl.add_row("R²",
                f"{results['Yellow Taxi']['r2']:.4f}",
                f"{results['HVFHV']['r2']:.4f}")
    tbl.add_row("N",
                f"{results['Yellow Taxi']['n']:,}",
                f"{results['HVFHV']['n']:,}")
    tbl.add_row("RMSE",
                f"${results['Yellow Taxi']['rmse']:.2f}",
                f"${results['HVFHV']['rmse']:.2f}")
    console.print(tbl)

    # Side-by-side coefficient chart
    _ensure()
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5), sharey=True)
    fig.suptitle("Fare Determinants — Yellow Taxi vs HVFHV (Standardized Coefficients)",
                 fontweight="bold")

    for ax, (label, res) in zip([ax1, ax2], results.items()):
        named = list(zip(feature_labels, res["coeffs"]))
        named.sort(key=lambda x: abs(x[1]), reverse=True)
        feat_names, vals = zip(*named)
        colors_bar = ["#E74C3C" if v > 0 else "#3498DB" for v in vals]
        bars = ax.barh(feat_names, vals, color=colors_bar, alpha=0.85)
        ax.bar_label(bars, labels=[f"{v:+.3f}" for v in vals], padding=4, fontsize=9)
        ax.axvline(0, color="black", linewidth=0.8)
        ax.set_xlabel("Standardized Coefficient")
        ax.set_title(f"{label}  (R² = {res['r2']:.3f}, N = {res['n']:,})")
        ax.grid(axis="x", alpha=0.3)

    plt.tight_layout()
    out = FIGURES_DIR / "fare_determinants_comparison.png"
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    console.print(f"[green]Saved:[/green] {out}")


def run_tip_analysis(console: Console, conn=None) -> None:
    console.rule("[bold]5.6 Tip Analysis[/bold]")
    _close = conn is None
    if _close:
        conn = get_connection()

    by_payment = conn.execute("""
        SELECT
            payment_type,
            COUNT(*) AS n,
            ROUND(AVG(tip_amount), 2)   AS avg_tip,
            ROUND(MEDIAN(tip_amount), 2) AS med_tip,
            ROUND(AVG(tip_amount / NULLIF(fare_amount,0)) * 100, 1) AS avg_tip_pct,
            ROUND(COUNT(*) FILTER (WHERE tip_amount > 0) * 100.0 / COUNT(*), 1) AS tip_rate
        FROM yellow_trips
        WHERE is_invalid = FALSE AND payment_type IN (1,2)
        GROUP BY payment_type
        ORDER BY payment_type
    """).fetchall()

    by_hour = conn.execute("""
        SELECT
            HOUR(pickup_datetime) AS hour,
            ROUND(AVG(tip_amount), 2) AS avg_tip,
            ROUND(AVG(tip_amount / NULLIF(fare_amount,0)) * 100, 1) AS avg_tip_pct
        FROM yellow_trips
        WHERE is_invalid = FALSE AND payment_type = 1
        GROUP BY hour ORDER BY hour
    """).fetchall()

    if _close:
        conn.close()

    pay_labels = {1: "Credit Card", 2: "Cash"}
    tbl = Table(box=box.SIMPLE, header_style="bold", title="Tip by Payment Type (Yellow)")
    tbl.add_column("Payment Type", style="cyan")
    tbl.add_column("Trips",        justify="right")
    tbl.add_column("Avg Tip ($)",  justify="right")
    tbl.add_column("Median Tip",   justify="right")
    tbl.add_column("Avg Tip %",    justify="right")
    tbl.add_column("Tip Rate",     justify="right")
    for row in by_payment:
        pt, n, avg, med, pct, rate = row
        tbl.add_row(pay_labels.get(pt, str(pt)), f"{n:,}",
                    f"${avg}", f"${med}", f"{pct}%", f"{rate}%")
    console.print(tbl)

    _ensure()
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5))
    fig.suptitle("Tip Analysis — Yellow Taxi", fontweight="bold")

    # By payment type
    pt_names = [pay_labels.get(r[0], str(r[0])) for r in by_payment]
    tip_bars = ax1.bar(pt_names, [r[2] for r in by_payment], color=[COLORS["yellow"], COLORS["fhv"]], alpha=0.85)
    ax1.bar_label(tip_bars, labels=[f"${r[2]:.2f}" for r in by_payment], padding=3, fontsize=9)
    ax1_2 = ax1.twinx()
    ax1_2.plot(pt_names, [r[4] for r in by_payment], "ro--", label="Tip %")
    ax1.set_ylabel("Avg Tip ($)")
    ax1_2.set_ylabel("Avg Tip %")
    ax1.set_title("Tip by Payment Type")
    ax1.grid(axis="y", alpha=0.3)

    # By hour (credit card)
    hours = [r[0] for r in by_hour]
    ax2.plot(hours, [r[2] for r in by_hour], color=COLORS["yellow"], linewidth=2, marker="o", markersize=3)
    ax2.set_xlabel("Hour of Day")
    ax2.set_ylabel("Avg Tip % of Fare")
    ax2.set_title("Tip % by Hour (Credit Card Only)")
    ax2.set_xticks(range(0, 24, 2))
    ax2.grid(alpha=0.3)

    plt.tight_layout()
    out = FIGURES_DIR / "tip_analysis.png"
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    console.print(f"[green]Saved:[/green] {out}")


def run_all(console: Console) -> None:
    conn = get_connection()
    run_speed(console, conn)
    run_fare_distance_regression(console, conn)
    run_fare_determinants(console, conn)
    run_fare_determinants_hvfhv(console, conn)
    run_fare_determinants_comparison(console, conn)
    run_tip_analysis(console, conn)
    conn.close()
