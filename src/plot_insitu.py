"""Phase 1 figures for the clean Juodkrantė turbidity table.

Run: uv run python -m src.plot_insitu
"""
from __future__ import annotations

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src import config as C

QC_COLORS = {"good": "#2a9d8f", "suspect": "#e76f51", "artifact": "#8d99ae"}


def load() -> pd.DataFrame:
    return pd.read_parquet(C.DATA_PROCESSED / "juodkrante_turbidity.parquet")


def shade_periods(ax, periods, color="#2a9d8f", alpha=0.10, label=None):
    for i, (a, b) in enumerate(periods):
        ax.axvspan(pd.Timestamp(a, tz="UTC"), pd.Timestamp(b, tz="UTC") + pd.Timedelta(days=1),
                   color=color, alpha=alpha, lw=0, label=label if i == 0 else None)


def fig_timeline(d: pd.DataFrame):
    fig, ax = plt.subplots(figsize=(15, 5.5))
    shade_periods(ax, C.PLAUSIBLE_PERIODS, label="plausible periods (first-pass QC)")
    v = d[d.turbidity.notna()]
    for flag in ["suspect", "good"]:
        x = v[(v.qc_flag == flag) & ~v.artifact]
        ax.scatter(x.time_utc, x.turbidity, s=0.3, c=QC_COLORS[flag], label=f"{flag} (n={len(x):,})", rasterized=True)
    x = v[v.artifact]
    ax.scatter(x.time_utc, x.turbidity, s=0.3, c=QC_COLORS["artifact"], label=f"artifact >1000 FNU (n={len(x):,})", rasterized=True)
    ax.set_yscale("log")
    ax.set_ylim(0.01, 5000)
    ax.axvline(pd.Timestamp(C.NEW_STATION_START, tz="UTC"), color="k", ls="--", lw=1)
    ax.text(pd.Timestamp(C.NEW_STATION_START, tz="UTC"), 2500, " new station →", fontsize=9, va="top")
    ax.text(pd.Timestamp("2020-02-01", tz="UTC"), 2500, "old station (NTU / FBU, unit unclear)", fontsize=9, va="top")
    ax.set_ylabel("turbidity (log scale)  –  FNU new station")
    ax.set_title("Juodkrantė in-situ turbidity 2020–2026, 10-min values, UTC, coloured by QC flag")
    ax.legend(loc="lower left", markerscale=15, fontsize=8, ncol=2)
    ax.grid(alpha=0.3, which="both", axis="y")
    fig.tight_layout()
    fig.savefig(C.FIGURES / "01_turbidity_timeline.png", dpi=150)
    plt.close(fig)


def monthly_table(d: pd.DataFrame) -> pd.DataFrame:
    """Monthly median (artifacts excluded) and % missing vs. expected 10-min slots."""
    x = d.set_index("time_utc")
    x.index = x.index.tz_localize(None)
    valid = x.turbidity.where(~x.artifact)
    m = pd.DataFrame({
        "median": valid.resample("MS").median(),
        "median_incl_artifacts": x.turbidity.resample("MS").median(),
        "n_valid": valid.resample("MS").count(),
    })
    # expected number of slots per month at the native interval (10 min)
    m["expected"] = m.index.days_in_month * 144
    m["pct_missing"] = (100 * (1 - m.n_valid / m.expected)).clip(0, 100)
    full = pd.date_range("2020-01-01", "2026-09-01", freq="MS")
    m = m.reindex(full)
    m["pct_missing"] = m["pct_missing"].fillna(100)
    m.index.name = "month"
    return m


def fig_monthly(d: pd.DataFrame):
    m = monthly_table(d)
    m.round(2).to_csv(C.DATA_PROCESSED / "juodkrante_monthly.csv")
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(15, 7), sharex=True, gridspec_kw={"height_ratios": [2, 1]})
    idx = m.index.tz_localize("UTC")
    shade_periods(ax1, C.PLAUSIBLE_PERIODS, label="plausible periods")
    ax1.plot(idx, m["median"], "o-", ms=3, color="#264653", label="monthly median (artifacts excluded)")
    ax1.set_yscale("log")
    ax1.set_ylabel("turbidity, monthly median")
    ax1.axvline(pd.Timestamp(C.NEW_STATION_START, tz="UTC"), color="k", ls="--", lw=1)
    ax1.grid(alpha=0.3, which="both")
    ax1.legend(loc="upper left", fontsize=8)
    ax1.set_title("Monthly median turbidity and data completeness (compare with README data-quality table)")
    shade_periods(ax2, C.PLAUSIBLE_PERIODS)
    ax2.bar(idx, m["pct_missing"], width=25, color="#e76f51")
    ax2.set_ylabel("% missing\n(zeros, NaN, artifacts)")
    ax2.set_ylim(0, 100)
    ax2.xaxis.set_major_locator(mdates.YearLocator())
    ax2.xaxis.set_minor_locator(mdates.MonthLocator())
    ax2.grid(alpha=0.3, axis="y")
    fig.tight_layout()
    fig.savefig(C.FIGURES / "02_turbidity_monthly_median.png", dpi=150)
    plt.close(fig)
    return m


def fig_zoom(d: pd.DataFrame):
    n = len(C.PLAUSIBLE_PERIODS)
    fig, axes = plt.subplots(n, 1, figsize=(15, 3.6 * n))
    for ax, (a, b) in zip(axes, C.PLAUSIBLE_PERIODS):
        t0, t1 = pd.Timestamp(a, tz="UTC"), pd.Timestamp(b, tz="UTC") + pd.Timedelta(days=1)
        x = d[(d.time_utc >= t0) & (d.time_utc < t1) & d.turbidity.notna() & ~d.artifact]
        good = x[x.qc_flag == "good"]
        ax.scatter(good.time_utc, good.turbidity, s=0.4, c=QC_COLORS["good"], label="good", rasterized=True)
        sus = x[x.qc_flag == "suspect"]
        ax.scatter(sus.time_utc, sus.turbidity, s=0.4, c=QC_COLORS["suspect"], label="suspect (<1 FNU, under ice)", rasterized=True)
        sp = x[x.spike]
        ax.scatter(sp.time_utc, sp.turbidity, s=6, facecolors="none", edgecolors="k", lw=0.4, label="spike flag")
        daily = good.set_index("time_utc").turbidity.resample("1D").median()
        ax.plot(daily.index, daily.values, color="#264653", lw=1.2, label="daily median (good)")
        n_art = int(d[(d.time_utc >= t0) & (d.time_utc < t1)].artifact.sum())
        ax.set_title(f"Plausible period {a} → {b}   (good n={len(good):,}; artifacts >1000 FNU hidden: {n_art:,})", fontsize=10)
        top = np.nanpercentile(good.turbidity, 99.5) if len(good) else 100
        ax.set_ylim(0, top * 1.15)
        ax.set_ylabel("Turb_ss, FNU")
        ax.grid(alpha=0.3)
        ax.legend(loc="upper right", fontsize=7, markerscale=5)
    fig.tight_layout()
    fig.savefig(C.FIGURES / "03_turbidity_plausible_zoom.png", dpi=150)
    plt.close(fig)


def main():
    d = load()
    fig_timeline(d)
    m = fig_monthly(d)
    fig_zoom(d)
    pd.set_option("display.width", 140)
    print(m[["median", "median_incl_artifacts", "pct_missing"]].round(1).to_string())


if __name__ == "__main__":
    main()
