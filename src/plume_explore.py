"""Exploratory: find clear Sentinel-2 scenes with a visible turbidity plume in the Lithuanian part of the
Curonian Lagoon and relate them to ERA5 wind and the Juodkrantė sensor. Not one of the PLAN.md phases.

Per clear daily L2A mosaic (Mar–Nov 2017–2026):
  - lagoon-wide red (B4) percentiles over clear open water -> plume "contrast" = B4 p90 / p10
  - B4 at the station sample point (3×3 median) relative to the lagoon median -> "station / lagoon"
  - ERA5 10 m wind at the lagoon centre, vector mean over the 6 h and 24 h before the overpass
  - Juodkrantė in-situ turbidity, median ±60 min (non-artifact; qc flag reported)

Run:  uv run python -m src.plume_explore            (Earth Engine scan is cached in data/processed)
      uv run python -m src.plume_explore --refresh  (redo the scan)
Outputs:
  data/processed/plume_scan.csv
  outputs/figures/10_plume_candidates.png      top candidates, true colour, wind arrow, sensor value
  outputs/figures/11_station_vs_wind.png       does turbid water reach the station, by wind direction
  outputs/figures/plume/<date>.png              each candidate: true colour + red-band map
"""
from __future__ import annotations

import argparse
import io
import math

import ee
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import requests
from PIL import Image

from src import config as C
from src.station_location import TO_UTM
from src.turbidity_contrast import window_geom

L2A = "COPERNICUS/S2_SR_HARMONIZED"
CSP = "GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED"
ERA5 = "ECMWF/ERA5/HOURLY"
GSW = "JRC/GSW1_4/GlobalSurfaceWater"
OUT_CSV = C.DATA_PROCESSED / "plume_scan.csv"
PLUME_DIR = C.FIGURES / "plume"

# Lithuanian part of the lagoon. West edge runs just east of the Curonian Spit's lagoon shore so that no
# Baltic Sea pixels leak in; JRC water occurrence >= 90 % removes land, delta islands and harbours.
AOI_COORDS = [[21.130, 55.680], [21.420, 55.680], [21.420, 55.220], [20.970, 55.220], [20.990, 55.250],
              [21.020, 55.300], [21.075, 55.350], [21.095, 55.400], [21.100, 55.450], [21.122, 55.550],
              [21.125, 55.600], [21.130, 55.680]]
VIEW = (20.93, 21.45, 55.20, 55.72)  # lon0, lon1, lat0, lat1 of the pictures
WIND_PT = (21.22, 55.45)  # lagoon centre (ERA5 ~0.25°)
CLEAR_CS = 0.6
USE_BANDS = ["B2", "B3", "B4", "B5", "B6", "B8", "cs_cdf"]
MONTHS = (3, 11)
N_TOP = 24
BLOOM_REL = 0.5  # D-PLUME-3: lagoon p90 of B5 − (B4+B6)/2 divided by lagoon p90 of B4
# Nemunas mouths read off S2 (approximate, not surveyed; plume_samples/README.md)
MOUTHS = {"Atmata": (21.240, 55.335), "Pakalnė": (21.280, 55.310), "Skirvytė": (21.270, 55.260)}
COMPASS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]


def aoi() -> ee.Geometry:
    return ee.Geometry.Polygon([AOI_COORDS])


def water() -> ee.Image:
    return ee.Image(GSW).select("occurrence").gte(90).selfMask()


def l2a(start: str, end: str) -> ee.ImageCollection:
    return (ee.ImageCollection(L2A).filterBounds(aoi()).filterDate(start, end)
            .filter(ee.Filter.calendarRange(MONTHS[0], MONTHS[1], "month"))
            .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", 70))
            .linkCollection(ee.ImageCollection(CSP), ["cs_cdf"])
            .filter(ee.Filter.listContains("system:band_names", "cs_cdf"))
            # band order of the QA/MSK bands differs between processing baselines -> keep only what is used
            .select(USE_BANDS))


def daily_mosaics(start: str, end: str) -> ee.ImageCollection:
    col = l2a(start, end)
    days = col.aggregate_array("system:time_start").map(lambda t: ee.Date(t).format("YYYY-MM-dd")).distinct()

    def mk(d):
        d0 = ee.Date.parse("YYYY-MM-dd", d)
        sub = col.filterDate(d0, d0.advance(1, "day"))
        return sub.mosaic().set({"date": d, "system:time_start": sub.aggregate_min("system:time_start")})

    return ee.ImageCollection(days.map(mk))


def mosaic_on(date: str) -> ee.Image:
    d0 = ee.Date(date)
    return l2a(date, d0.advance(1, "day").format("YYYY-MM-dd").getInfo()).mosaic()


def scan(refresh: bool = False) -> pd.DataFrame:
    if OUT_CSV.exists() and not refresh:
        return pd.read_csv(OUT_CSV, parse_dates=["time_utc"])
    geom, wmask = aoi(), water()
    x, y = TO_UTM.transform(C.SAMPLE_LON, C.SAMPLE_LAT)
    win = window_geom(x, y)
    wpt = ee.Geometry.Point(WIND_PT)
    era = ee.ImageCollection(ERA5).select(["u_component_of_wind_10m", "v_component_of_wind_10m"])
    uv = ["u_component_of_wind_10m", "v_component_of_wind_10m"]
    bands = ["B2", "B3", "B4", "B5", "B6"]

    def feat(im):
        t = ee.Date(im.get("system:time_start"))
        # D-PLUME-1: fractions are over ALL lagoon water pixels; no data (outside the swath) counts as not clear
        clear = im.select("cs_cdf").gte(CLEAR_CS).unmask(0).rename("clear")
        valid = im.select("B4").mask().gt(0).unmask(0).rename("cover")
        refl = im.select(bands).divide(10000)
        refl = refl.updateMask(refl.reduce(ee.Reducer.min()).gt(0))  # scattered zero-value pixels (D-PRE-1)
        bright = refl.select("B2").gt(0.08).rename("bright")  # ice / snow / haze (D-PLUME-2)
        # bloom index (D-PLUME-3): red-edge B5 peak above the B4–B6 baseline; high for cyanobacteria / chlorophyll
        refl = refl.addBands(refl.expression("b('B5') - (b('B4') + b('B6')) / 2").rename("BLI"))
        cf = (clear.addBands(valid).updateMask(wmask)
              .reduceRegion(ee.Reducer.mean(), geom, 120, maxPixels=1e9))
        cf = ee.Dictionary(cf).combine(bright.updateMask(clear).updateMask(wmask)
                                       .reduceRegion(ee.Reducer.mean(), geom, 120, maxPixels=1e9))
        refl = refl.updateMask(bright.Not())
        pct = refl.updateMask(clear).updateMask(wmask).reduceRegion(
            ee.Reducer.percentile([10, 50, 90]), geom, 120, maxPixels=1e9)
        st = (refl.updateMask(clear).rename([f"st_{b}" for b in bands + ["BLI"]])
              .reduceRegion(ee.Reducer.median(), win, 10, "EPSG:32634"))
        w24 = era.filterDate(t.advance(-24, "hour"), t).mean().reduceRegion(ee.Reducer.mean(), wpt, 1000)
        w6 = era.filterDate(t.advance(-6, "hour"), t).mean().reduceRegion(ee.Reducer.mean(), wpt, 1000)
        w24, w6 = ee.Dictionary(w24), ee.Dictionary(w6)  # empty if ERA5 has no hours yet -> -999
        wd = ee.Dictionary({"u24": w24.get(uv[0], -999), "v24": w24.get(uv[1], -999),
                            "u6": w6.get(uv[0], -999), "v6": w6.get(uv[1], -999)})
        d = (ee.Dictionary(cf).combine(pct).combine(st).combine(wd)
             .set("date", im.get("date")).set("t_ms", im.get("system:time_start")))
        return ee.Feature(None, d)

    rows = []
    for yr in range(2017, 2027):
        cache = C.DATA_INTERIM / f"plume_scan_{yr}.csv"
        if cache.exists() and not refresh:
            part = pd.read_csv(cache).to_dict("records")
        else:
            try:
                part = [f["properties"] for f in
                        daily_mosaics(f"{yr}-01-01", f"{yr + 1}-01-01").map(feat).getInfo()["features"]]
            except ee.EEException as e:  # memory / time limit -> split per month
                print(f"  {yr}: whole year failed ({e}); splitting per month")
                part = []
                for m in range(MONTHS[0], MONTHS[1] + 1):
                    s0 = f"{yr}-{m:02d}-01"
                    s1 = f"{yr + (m == 12)}-{m % 12 + 1:02d}-01"
                    part += [f["properties"] for f in daily_mosaics(s0, s1).map(feat).getInfo()["features"]]
            pd.DataFrame(part).to_csv(cache, index=False)
        rows += part
        print(f"  {yr}: {len(part)} daily mosaics")
    df = pd.DataFrame(rows)
    df["time_utc"] = pd.to_datetime(df.pop("t_ms"), unit="ms", utc=True)
    df[["u24", "v24", "u6", "v6"]] = df[["u24", "v24", "u6", "v6"]].replace(-999, np.nan)
    df = df.rename(columns={"clear": "clear_frac"}).sort_values("time_utc").reset_index(drop=True)
    df.to_csv(OUT_CSV, index=False)
    return df


def wind_cols(df: pd.DataFrame) -> pd.DataFrame:
    for h in ("24", "6"):
        u, v = df[f"u{h}"], df[f"v{h}"]
        df[f"wspd{h}"] = np.hypot(u, v)
        df[f"wfrom{h}"] = (np.degrees(np.arctan2(-u, -v)) + 360) % 360  # meteorological: direction wind comes FROM
    return df


def compass(deg: float) -> str:
    return "–" if pd.isna(deg) else COMPASS[int((deg + 11.25) // 22.5) % 16]


def add_insitu(df: pd.DataFrame) -> pd.DataFrame:
    ins = pd.read_parquet(C.DATA_PROCESSED / "juodkrante_turbidity.parquet")
    ins = ins[ins.turbidity.notna() & ~ins.artifact].set_index("time_utc").sort_index()
    if ins.index.tz is None:
        ins.index = ins.index.tz_localize("UTC")
    vals, flags = [], []
    for t in df.time_utc:
        w = ins.loc[t - pd.Timedelta("60min"): t + pd.Timedelta("60min")]
        if len(w) < 3:
            vals.append(np.nan); flags.append("none")
            continue
        good = w[(w.qc_flag == "good") & ~w.spike]
        use = good if len(good) >= 3 else w
        vals.append(use.turbidity.median())
        flags.append("good" if len(good) >= 3 else str(w.qc_flag.mode().iat[0]))
    df["insitu_fnu"], df["insitu_flag"] = vals, flags
    return df


def fetch_png(img: ee.Image, dim: int = 900) -> np.ndarray:
    lon0, lon1, lat0, lat1 = VIEW
    region = ee.Geometry.Rectangle([lon0, lat0, lon1, lat1], "EPSG:4326", False)
    url = img.getThumbURL({"region": region, "dimensions": dim, "crs": "EPSG:4326", "format": "png"})
    r = requests.get(url, timeout=180)
    r.raise_for_status()
    return np.asarray(Image.open(io.BytesIO(r.content)).convert("RGB"))


def pictures(date: str) -> tuple[np.ndarray, np.ndarray]:
    cache_rgb, cache_red = PLUME_DIR / f".{date}_rgb.png", PLUME_DIR / f".{date}_red.png"
    if cache_rgb.exists() and cache_red.exists():
        return np.asarray(Image.open(cache_rgb)), np.asarray(Image.open(cache_red))
    im = mosaic_on(date)
    refl = im.select(["B4", "B3", "B2"]).divide(10000)
    rgb = fetch_png(refl.visualize(min=0, max=0.12, gamma=1.3))
    red = fetch_png(refl.select("B4").updateMask(water()).visualize(
        min=0.01, max=0.08, palette=["#440154", "#3b528b", "#21918c", "#5ec962", "#fde725"]))
    Image.fromarray(rgb).save(cache_rgb)
    Image.fromarray(red).save(cache_red)
    return rgb, red


def draw_map(ax, arr, row, small: bool = False):
    lon0, lon1, lat0, lat1 = VIEW
    ax.imshow(arr, extent=[lon0, lon1, lat0, lat1], interpolation="nearest")
    ax.set_aspect(1 / math.cos(math.radians((lat0 + lat1) / 2)))
    ax.plot(C.SAMPLE_LON, C.SAMPLE_LAT, marker="o", ms=5 if small else 8, mfc="none", mec="red", mew=1.6)
    if not small:
        ax.annotate("Juodkrantė sensor", (C.SAMPLE_LON, C.SAMPLE_LAT), xytext=(8, 6),
                    textcoords="offset points", color="red", fontsize=9, weight="bold")
    u, v = row.u24, row.v24
    if pd.notna(u):
        k, x0, y0 = 0.006, 21.37, 55.64  # 10 m/s -> 0.06° lat
        coslat = math.cos(math.radians(y0))
        ax.annotate("", xy=(x0 + u * k / coslat, y0 + v * k), xytext=(x0, y0),
                    arrowprops=dict(arrowstyle="-|>", color="white", lw=2.2 if not small else 1.6,
                                    mutation_scale=14 if not small else 9))
        ax.plot(x0, y0, "o", color="white", ms=3)
    ax.plot(*zip(*AOI_COORDS), color="yellow", lw=0.6 if small else 0.9, alpha=0.8)
    for name, (mx, my) in MOUTHS.items():
        ax.plot(mx, my, marker="^", ms=4 if small else 7, color="orange", mec="black", mew=0.5)
        if not small:
            ax.annotate(name, (mx, my), xytext=(5, -3), textcoords="offset points", color="orange", fontsize=8)
    ax.set_xlim(lon0, lon1); ax.set_ylim(lat0, lat1)
    ax.set_xticks([]); ax.set_yticks([])


def label(row) -> str:
    ins = "no data" if pd.isna(row.insitu_fnu) else f"{row.insitu_fnu:.0f} FNU ({row.insitu_flag})"
    return (f"{row.date}  B4 spread {row.spread:.3f}  bloom idx {row.bli_rel:.2f}\n"
            f"wind 24 h: from {compass(row.wfrom24)} {row.wspd24:.1f} m/s\n"
            f"sensor: {ins}")


def candidate_figures(top: pd.DataFrame, path, title: str):
    """Contact sheet of `top` + one two-panel figure per date in outputs/figures/plume/."""
    ncol = 6
    nrow = math.ceil(len(top) / ncol)
    sheet, axs = plt.subplots(nrow, ncol, figsize=(ncol * 3.1, nrow * 3.9), squeeze=False)
    for ax, (_, row) in zip(np.ravel(axs), top.iterrows()):
        print(f"  pictures {row.date}")
        rgb, red = pictures(row.date)
        draw_map(ax, rgb, row, small=True)
        ax.set_title(label(row), fontsize=7.5, loc="left")
        f, (a1, a2) = plt.subplots(1, 2, figsize=(13, 7.6))
        draw_map(a1, rgb, row); a1.set_title("True colour (L2A, stretched for water)")
        draw_map(a2, red, row); a2.set_title("Red B4 reflectance, water only (0.01 → 0.08)")
        f.suptitle(label(row).replace("\n", "   |   ") + "   |   white arrow = where the wind blows TO",
                   fontsize=10)
        f.tight_layout(); f.savefig(PLUME_DIR / f"{row.date}.png", dpi=150); plt.close(f)
    for ax in np.ravel(axs)[len(top):]:
        ax.axis("off")
    sheet.suptitle(title + "\nRed circle = sensor sample point; yellow line = scan AOI; white arrow = 24 h mean "
                   "ERA5 wind, pointing where it blows TO", fontsize=11)
    sheet.tight_layout(rect=[0, 0, 1, 0.95])
    sheet.savefig(path, dpi=130); plt.close(sheet)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()
    ee.Initialize(project=C.EE_PROJECT)
    PLUME_DIR.mkdir(parents=True, exist_ok=True)

    print("Scanning daily L2A mosaics over the lagoon (cached after the first run)…")
    df = wind_cols(scan(args.refresh))
    df["ice"] = (df["bright"] > 0.02) | (df["B2_p50"] > 0.08)  # D-PLUME-2
    df["contrast"] = df["B4_p90"] / df["B4_p10"]
    df["spread"] = df["B4_p90"] - df["B4_p10"]  # D-PLUME-4: ranking metric
    df["bli_rel"] = df["BLI_p90"] / df["B4_p90"]  # D-PLUME-3: red-edge excess relative to red
    df["bloom_like"] = df["bli_rel"] >= BLOOM_REL
    df["st_rel"] = df["st_B4"] / df["B4_p50"]
    df = add_insitu(df)
    df.to_csv(OUT_CSV.with_name("plume_scan_enriched.csv"), index=False)

    ok = df[(df.clear_frac >= 0.85) & ~df.ice & df.B4_p10.notna()]
    sed = ok[~ok.bloom_like].sort_values("spread", ascending=False).head(N_TOP)
    blm = ok[ok.bloom_like].sort_values("spread", ascending=False).head(12)
    print(f"{len(df)} daily mosaics, {len(ok)} with ≥85 % of the lagoon clear and no ice "
          f"({ok.bloom_like.sum()} bloom-like)")
    cols = ["date", "spread", "B4_p10", "B4_p90", "bli_rel", "st_rel", "wfrom24", "wspd24", "insitu_fnu",
            "insitu_flag"]
    print("sediment-like:\n" + sed[cols].round(3).to_string(index=False))
    print("bloom-like:\n" + blm[cols].round(3).to_string(index=False))
    candidate_figures(sed, C.FIGURES / "10_plume_candidates.png",
                      "Sediment-like candidates: clear lagoon scenes with the largest red-band spread (B4 p90 − p10), "
                      f"bloom index < {BLOOM_REL} (Mar–Nov 2017–2026)")
    candidate_figures(blm, C.FIGURES / "10b_bloom_candidates.png",
                      f"Bloom-like scenes (bloom index ≥ {BLOOM_REL}) with the largest red-band spread")

    # does turbid water reach the station? station / lagoon-median red vs wind direction
    v = df[(df.clear_frac >= 0.7) & ~df.ice & df.st_rel.notna() & df.wfrom24.notna()]
    fig = plt.figure(figsize=(13, 6.2))
    a = fig.add_subplot(1, 2, 1, projection="polar")
    a.set_theta_zero_location("N"); a.set_theta_direction(-1)
    s = a.scatter(np.radians(v.wfrom24), v.st_rel, c=v.wspd24, cmap="plasma", s=18, vmin=0, vmax=12)
    a.set_title(f"Station red (B4) ÷ lagoon median, by 24 h wind FROM direction\n"
                f"> 1 = water at the sensor more turbid than the lagoon (n = {len(v)} clear scenes)", fontsize=10)
    a.set_rlim(0, min(3, max(2, v.st_rel.quantile(0.98))))
    fig.colorbar(s, ax=a, pad=0.1, shrink=0.7, label="wind speed m/s")
    b = fig.add_subplot(1, 2, 2)
    sect = (((v.wfrom24 + 22.5) // 45) % 8).astype(int)
    names = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    data = [v.st_rel[sect == i].to_numpy() for i in range(8)]
    b.boxplot(data, tick_labels=[f"{n}\n(n={len(d)})" for n, d in zip(names, data)], showfliers=False)
    b.axhline(1, color="grey", lw=0.8, ls="--")
    b.set_ylabel("station B4 ÷ lagoon median B4"); b.set_xlabel("24 h mean wind FROM")
    b.set_title("Same, grouped into 8 wind sectors", fontsize=10)
    fig.tight_layout(); fig.savefig(C.FIGURES / "11_station_vs_wind.png", dpi=150); plt.close(fig)
    print("Saved figures 10, 11 and outputs/figures/plume/")


if __name__ == "__main__":
    main()
