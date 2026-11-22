"""Visual sanity check: do clear S2 scenes at low / medium / high in-situ turbidity look different?

Preliminary (not the Phase 4 match-up): L2A only, Cloud Score+ cs_cdf ≥ 0.8 over the 3×3 window at the
sample point, in-situ = median of good, non-artifact, non-spike 10-min values within ±60 min (≥ 3 values).
All scenes are shown with ONE common stretch so brightness differences are real.

Run: uv run python -m src.turbidity_contrast
"""
from __future__ import annotations

import ee
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src import config as C
from src.station_location import TO_UTM, fetch

L2A = "COPERNICUS/S2_SR_HARMONIZED"
CSP = "GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED"
BANDS = ["B2", "B3", "B4", "B5", "B8"]
OUT_CSV = C.DATA_INTERIM / "contrast_candidates.csv"


def window_geom(x: float, y: float) -> ee.Geometry:
    """Exact 3×3 native-pixel window around the pixel containing (x, y), UTM 34N."""
    px, py = np.floor(x / 10) * 10, np.floor(y / 10) * 10
    return ee.Geometry.Rectangle([px - 10, py - 10, px + 20, py + 20], ee.Projection("EPSG:32634"), False)


def candidates(refresh: bool = False) -> pd.DataFrame:
    if OUT_CSV.exists() and not refresh:
        return pd.read_csv(OUT_CSV, parse_dates=["time_utc"])
    x, y = TO_UTM.transform(C.SAMPLE_LON, C.SAMPLE_LAT)
    win = window_geom(x, y)
    ctx = ee.Geometry.Point(C.SAMPLE_LON, C.SAMPLE_LAT).buffer(1500)
    col = (ee.ImageCollection(L2A).filterBounds(win).filterDate(C.NEW_STATION_START, "2026-09-15")
           .linkCollection(ee.ImageCollection(CSP), ["cs_cdf"]))

    def feat(im):
        v = im.select(BANDS + ["cs_cdf"]).reduceRegion(ee.Reducer.median(), win, 10, "EPSG:32634")
        c = im.select("cs_cdf").reduceRegion(ee.Reducer.mean(), ctx, 60)
        cs = c.get("cs_cdf")  # null when Cloud Score+ is missing / masked -> -1
        cs = ee.Algorithms.If(ee.Algorithms.IsEqual(cs, None), -1, cs)
        return ee.Feature(None, v).set({"cs_ctx": cs, "id": im.get("system:index"),
                                        "t": im.get("system:time_start")})

    rows = ee.FeatureCollection(col.map(feat)).getInfo()["features"]
    df = pd.DataFrame([r["properties"] for r in rows])
    df["time_utc"] = pd.to_datetime(df.t, unit="ms", utc=True)
    # same acquisition appears in tiles T34UDG and T34UEG -> keep one per day (T34UDG sorts first)
    df["date"] = df.time_utc.dt.date
    df = df.sort_values(["date", "id"]).drop_duplicates("date").drop(columns="date")
    df.to_csv(OUT_CSV, index=False)
    return df


def insitu_median(df: pd.DataFrame, ins: pd.DataFrame, win_min: int = 60) -> pd.DataFrame:
    ok = ins[(ins.qc_flag == "good") & ~ins.artifact & ~ins.spike].set_index("time_utc").turbidity
    med, n = [], []
    for t in df.time_utc:
        v = ok[t - pd.Timedelta(minutes=win_min): t + pd.Timedelta(minutes=win_min)]
        med.append(v.median() if len(v) >= 3 else np.nan)
        n.append(len(v))
    return df.assign(turb=med, n_insitu=n)


def main():
    ee.Initialize(project=C.EE_PROJECT)
    ins = pd.read_parquet(C.DATA_PROCESSED / "juodkrante_turbidity.parquet")
    df = insitu_median(candidates(refresh="--refresh" in __import__("sys").argv), ins)
    for b in BANDS:
        df[b] = df[b] / 10000
    # ice/snow/haze: lagoon water here has blue B2 < 0.06; ice ~0.1–0.3 (e.g. 2026-03-14 B4 = 0.12)
    clear = df[(df.cs_cdf >= 0.8) & df.turb.notna() & (df.B2 < 0.08)].copy()
    print(f"{len(df)} L2A overpasses, {len(clear)} clear (cs_cdf≥0.8 at point) with good in-situ ±1 h")
    print(clear.sort_values("turb")[["time_utc", "turb", "n_insitu", "cs_ctx", "B2", "B4", "B5"]].round(4).head(8).to_string())

    # Picks: among scenes whose 3 km context is also clear, the lowest, median and highest turbidity
    nice = clear[clear.cs_ctx >= 0.9].sort_values("turb").reset_index(drop=True)
    picks = nice.iloc[[0, len(nice) // 2, len(nice) - 1]]
    labels = ["LOW", "MEDIUM", "HIGH"]

    sx, sy = TO_UTM.transform(C.SAMPLE_LON, C.SAMPLE_LAT)
    chips = []
    for _, r in picks.iterrows():
        a, ext = fetch(f"{L2A}/{r.id}", sx, sy, 1500, bands=("B4", "B3", "B2", "B8", "B5"))
        chips.append((a / 10000, ext))
    # common scales from water pixels (NIR < 0.05) of all three scenes
    water = np.concatenate([a[a[..., 3] < 0.05] for a, _ in chips])
    rgb_hi = np.percentile(water[:, :3], 99.5)
    b4_lo, b4_hi = np.percentile(water[:, 0], [1, 99])

    fig = plt.figure(figsize=(16, 15.5))
    gs = fig.add_gridspec(4, 3, height_ratios=[1, 1, 1, 1.05], hspace=0.28, wspace=0.18)
    for i, ((_, r), (a, ext), lab) in enumerate(zip(picks.iterrows(), chips, labels)):
        e = (ext[0] - sx, ext[1] - sx, ext[2] - sy, ext[3] - sy)
        title = f"{lab}: {r.turb:.1f} FNU  –  {r.time_utc:%Y-%m-%d %H:%M} UTC"
        ax = fig.add_subplot(gs[i, 0])
        ax.imshow(np.clip(a[..., :3] / rgb_hi, 0, 1) ** (1 / 1.3), extent=e, interpolation="nearest")
        ax.set_title(f"{title}\ntrue colour, common stretch", fontsize=10)
        ax = fig.add_subplot(gs[i, 1])
        land = a[..., 3] >= 0.05
        b4 = np.ma.array(a[..., 0], mask=land)
        im = ax.imshow(b4, extent=e, cmap="viridis", vmin=b4_lo, vmax=b4_hi, interpolation="nearest")
        ax.set_facecolor("0.85")
        ax.set_title(f"red reflectance B4 (land grey)\n3×3 at sample point: {r.B4:.4f}", fontsize=10)
        plt.colorbar(im, ax=ax, fraction=0.046)
        ax = fig.add_subplot(gs[i, 2])
        im = ax.imshow(b4, extent=e, cmap="viridis", vmin=b4_lo, vmax=b4_hi, interpolation="nearest")
        ax.set_facecolor("0.85")
        ax.set_xlim(-300, 300); ax.set_ylim(-300, 300)
        ax.set_title("B4 zoom 600 m, same scale", fontsize=10)
        plt.colorbar(im, ax=ax, fraction=0.046)
        for axx in fig.axes[-5:]:
            if hasattr(axx, "plot") and axx.get_label() != "<colorbar>":
                axx.plot(0, 0, "+", color="red", ms=12, mew=2)

    for j, (b, name) in enumerate((("B4", "red B4"), ("B5", "red-edge B5"))):
        ax = fig.add_subplot(gs[3, j])
        ax.scatter(clear.turb, clear[b], s=22, c=clear.time_utc.dt.month, cmap="twilight", edgecolor="k", lw=0.3)
        ax.scatter(picks.turb, picks[b], s=120, facecolor="none", edgecolor="red", lw=1.5, label="shown above")
        rho = clear[["turb", b]].corr("spearman").iloc[0, 1]
        ax.set_xscale("log")
        ax.set_xlabel("in-situ turbidity, FNU (median ±1 h)")
        ax.set_ylabel(f"{name} reflectance, 3×3 median")
        ax.set_title(f"all clear overpasses (n={len(clear)}), Spearman ρ = {rho:.2f}", fontsize=10)
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8)
    ax = fig.add_subplot(gs[3, 2])
    ax.hist(clear.turb, bins=np.logspace(np.log10(clear.turb.min()), np.log10(clear.turb.max()), 20), color="#2a9d8f")
    ax.set_xscale("log")
    ax.set_xlabel("in-situ turbidity, FNU")
    ax.set_title("turbidity range covered by clear overpasses", fontsize=10)
    fig.suptitle("Do Sentinel-2 scenes look different at low / medium / high in-situ turbidity?  "
                 "(preliminary: L2A, sample point 100 m E, cs_cdf ≥ 0.8, no ice, good in-situ ±1 h)", fontsize=12, y=0.93)
    fig.savefig(C.FIGURES / "04b_turbidity_contrast.png", dpi=110, bbox_inches="tight")
    print("saved 04b_turbidity_contrast.png")


if __name__ == "__main__":
    main()
