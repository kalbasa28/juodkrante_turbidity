"""Showcase figure + simple plume metrics for hand-picked sediment-plume scenes (side task, not a PLAN.md phase).

Needs data/processed/plume_scan_enriched.csv from `src.plume_explore`.

Per scene, B4 (L2A, cs_cdf >= 0.6, B2 <= 0.08, JRC water >= 90 %) is fetched on a 60 m UTM 34N grid. The plume is
the set of water pixels with B4 >= threshold that are connected (8-neighbour) to water within 1.5 km of a Nemunas
mouth (D-PLUME-5). Metrics: area, centroid, main-axis orientation (PCA), bearing mouth -> centroid, maximum
distance from the nearest mouth, and whether the plume reaches the sensor sample point.

Also checks AOI_COORDS: no Baltic Sea pixels inside, sample point inside, how much lagoon water it leaves out.

Run:  uv run python -m src.plume_showcase
Outputs:
  outputs/figures/12_plume_showcase.png
  outputs/figures/10c_aoi_check.png
  data/processed/plume_metrics.csv
"""
from __future__ import annotations

import math

import ee
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.path import Path as MPath
from pyproj import Transformer

from src import config as C
from src import plume_explore as P

# D-PLUME-6: picked by eye from fig 10 (and cross-checked with ~/Documents/kursinis/04_data_processed/plume_samples)
SCENES = {"2018-04-08": "A: turbid Nemunas plume (clearest case)",
          "2018-04-13": "A: same flood event 5 days later, diffuse",
          "2019-04-03": "contrast: wind-mixed band along spit, delta clearer"}
B4_THR = 0.06  # D-PLUME-5
B4_SENS = (0.05, 0.07)
SEED_KM = 5.0
RES = 60.0  # m
OUT_CSV = C.DATA_PROCESSED / "plume_metrics.csv"
TO_UTM = Transformer.from_crs("EPSG:4326", "EPSG:32634", always_xy=True)
TO_LL = Transformer.from_crs("EPSG:32634", "EPSG:4326", always_xy=True)


def grid():
    lon0, lon1, lat0, lat1 = P.VIEW
    xs, ys = TO_UTM.transform([lon0, lon1, lon0, lon1], [lat0, lat0, lat1, lat1])
    x0, x1 = math.floor(min(xs) / RES) * RES, math.ceil(max(xs) / RES) * RES
    y0, y1 = math.floor(min(ys) / RES) * RES, math.ceil(max(ys) / RES) * RES
    w, h = int((x1 - x0) / RES), int((y1 - y0) / RES)
    xc = x0 + (np.arange(w) + 0.5) * RES
    yc = y1 - (np.arange(h) + 0.5) * RES
    return dict(x0=x0, y1=y1, w=w, h=h, X=np.tile(xc, (h, 1)), Y=np.tile(yc[:, None], (1, w)))


def fetch(img: ee.Image, g) -> np.ndarray:
    arr = ee.data.computePixels({
        "expression": img, "fileFormat": "NUMPY_NDARRAY",
        "grid": {"dimensions": {"width": g["w"], "height": g["h"]},
                 "affineTransform": {"scaleX": RES, "shearX": 0, "translateX": g["x0"],
                                     "shearY": 0, "scaleY": -RES, "translateY": g["y1"]},
                 "crsCode": "EPSG:32634"}})
    return {n: np.asarray(arr[n], dtype=float) for n in arr.dtype.names}


def grow(seed: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """8-connected region of `mask` reachable from `seed` (no scipy needed)."""
    cur = seed & mask
    while True:
        d = cur.copy()
        d[1:] |= cur[:-1]; d[:-1] |= cur[1:]
        d[:, 1:] |= d[:, :-1].copy(); d[:, :-1] |= d[:, 1:].copy()
        d &= mask
        if (d == cur).all():
            return cur
        cur = d


def erode(m: np.ndarray, n: int) -> np.ndarray:
    out = m.copy()
    for _ in range(n):
        e = out.copy()
        e[1:] &= out[:-1]; e[:-1] &= out[1:]; e[:, 1:] &= out[:, :-1]; e[:, :-1] &= out[:, 1:]
        out = e
    return out


def open_lagoon(water: np.ndarray, g) -> np.ndarray:
    """Open lagoon water: JRC water eroded by 2 px (drops river channels, harbours and shoreline pixels
    narrower than ~300 m) and connected to the central lagoon; south of the Klaipėda strait."""
    lon, lat = TO_LL.transform(g["X"], g["Y"])
    m = erode(water, 2) & (lat < 55.70)
    cx, cy = TO_UTM.transform(21.20, 55.45)
    seed = np.hypot(g["X"] - cx, g["Y"] - cy) <= 1000
    return grow(seed, m)


def bearing(dx: float, dy: float) -> float:
    return (math.degrees(math.atan2(dx, dy)) + 360) % 360


def mouths_utm():
    return {k: TO_UTM.transform(*v) for k, v in P.MOUTHS.items()}


def metrics(b4: np.ndarray, water: np.ndarray, g, thr: float) -> dict:
    mu = mouths_utm()
    dmin = np.min([np.hypot(g["X"] - mx, g["Y"] - my) for mx, my in mu.values()], axis=0)
    lag = open_lagoon(water, g)
    plume = grow(lag & (dmin <= SEED_KM * 1000) & (b4 >= thr), lag & (b4 >= thr))
    n = int(plume.sum())
    sx, sy = TO_UTM.transform(C.SAMPLE_LON, C.SAMPLE_LAT)
    near_st = np.hypot(g["X"] - sx, g["Y"] - sy) <= 500
    allt = lag & (b4 >= thr)
    out = {"b4_threshold": thr, "plume_px": n,
           "all_turbid_area_km2": allt.sum() * RES * RES / 1e6,
           "nearest_turbid_px_to_sensor_km": np.hypot(g["X"][allt] - sx, g["Y"][allt] - sy).min() / 1000
           if allt.any() else np.nan,
           "plume_area_km2": n * RES * RES / 1e6,
           "valid_lagoon_km2": lag.sum() * RES * RES / 1e6,
           "plume_share_of_lagoon": n / max(lag.sum(), 1),
           "lagoon_b4_p25": np.percentile(b4[lag], 25), "lagoon_b4_p50": np.percentile(b4[lag], 50),
           "lagoon_b4_p75": np.percentile(b4[lag], 75), "lagoon_b4_p90": np.percentile(b4[lag], 90)}
    if n == 0:
        return out
    x, y = g["X"][plume], g["Y"][plume]
    cx, cy = x.mean(), y.mean()
    lon, lat = TO_LL.transform(cx, cy)
    ev, evec = np.linalg.eigh(np.cov(np.vstack([x - cx, y - cy])))
    major = evec[:, 1]
    ax_x, ax_y = TO_UTM.transform(*P.MOUTHS["Atmata"])
    dist = dmin[plume]
    far = np.argmax(dist)
    flon, flat = TO_LL.transform(x[far], y[far])
    sd = np.hypot(x - sx, y - sy)
    out.update({
        "centroid_lat": lat, "centroid_lon": lon,
        "main_axis_deg": bearing(*major) % 180,  # orientation, 0 = N–S, 90 = E–W
        "elongation": math.sqrt(ev[1] / max(ev[0], 1e-9)),
        "bearing_atmata_to_centroid_deg": bearing(cx - ax_x, cy - ax_y),
        "max_dist_from_mouths_km": dist.max() / 1000,
        "farthest_lat": flat, "farthest_lon": flon,
        "min_dist_to_sensor_km": sd.min() / 1000,
        "reaches_sensor_500m": bool((plume & near_st).any()),
    })
    return out


def scene_image(date: str) -> ee.Image:
    im = P.mosaic_on(date)
    refl = im.select(["B2", "B4"]).divide(10000)
    ok = im.select("cs_cdf").gte(P.CLEAR_CS).And(refl.select("B2").lte(0.08)).And(refl.select("B4").gt(0))
    return (refl.select("B4").updateMask(ok).unmask(-1).rename("b4")
            .addBands(P.water().unmask(0).rename("water")).toFloat())


def aoi_check(g):
    """Is any Baltic Sea pixel inside AOI_COORDS? Is the sample point inside? Uses JRC water only."""
    w = fetch(P.water().unmask(0).rename("water").toFloat(), g)["water"] > 0
    lon, lat = TO_LL.transform(g["X"], g["Y"])
    inside = MPath(P.AOI_COORDS).contains_points(np.c_[lon.ravel(), lat.ravel()]).reshape(lon.shape)
    # sea = water connected to the western edge of the view south of the Klaipėda strait (spit separates it)
    seed = np.zeros_like(w); seed[:, 0] = lat[:, 0] > 55.35
    sea = grow(seed, w & (lat < 55.70))
    lagoon = w & ~sea & (lat < 55.70)
    res = {"sea_px_in_aoi": int((sea & inside).sum()),
           "lagoon_km2_in_aoi": (lagoon & inside).sum() * RES * RES / 1e6,
           "lagoon_km2_outside_aoi": (lagoon & ~inside & (lat <= 55.68) & (lat >= 55.22)).sum() * RES * RES / 1e6,
           "sample_point_in_aoi": bool(MPath(P.AOI_COORDS).contains_point((C.SAMPLE_LON, C.SAMPLE_LAT)))}
    lon0, lon1, lat0, lat1 = P.VIEW
    fig, ax = plt.subplots(figsize=(6, 9))
    rgb = np.zeros(w.shape + (3,))
    rgb[sea] = (0.2, 0.3, 0.8); rgb[lagoon & inside] = (0.3, 0.8, 0.4); rgb[lagoon & ~inside] = (0.95, 0.6, 0.2)
    rgb[~w] = 0.92
    ext = [g["X"].min(), g["X"].max(), g["Y"].min(), g["Y"].max()]
    ax.imshow(rgb, extent=ext, origin="upper")
    ax_x, ax_y = TO_UTM.transform(*zip(*P.AOI_COORDS))
    ax.plot(ax_x, ax_y, "k-", lw=1)
    sx, sy = TO_UTM.transform(C.SAMPLE_LON, C.SAMPLE_LAT)
    ax.plot(sx, sy, "o", mfc="none", mec="red", ms=8, mew=1.6)
    ax.set_title(f"AOI check (JRC water ≥ 90 %, 60 m)\nblue = sea, green = lagoon in AOI, orange = lagoon outside AOI\n"
                 f"sea pixels in AOI: {res['sea_px_in_aoi']}; sample point inside: {res['sample_point_in_aoi']}",
                 fontsize=9)
    ax.set_xticks([]); ax.set_yticks([])
    fig.tight_layout(); fig.savefig(C.FIGURES / "10c_aoi_check.png", dpi=150); plt.close(fig)
    return res


def main():
    ee.Initialize(project=C.EE_PROJECT)
    g = grid()
    print("AOI check:", aoi_check(g))
    scan = pd.read_csv(C.DATA_PROCESSED / "plume_scan_enriched.csv").set_index("date")
    rows, arrays = [], {}
    for d in SCENES:
        a = fetch(scene_image(d), g)
        b4, water = a["b4"], (a["water"] > 0) & (a["b4"] > 0)
        lon, lat = TO_LL.transform(g["X"], g["Y"])
        water &= (lat < 55.70)  # keep the Klaipėda strait / sea out
        arrays[d] = (b4, water)
        s = scan.loc[d]
        for thr in (B4_THR, *B4_SENS):
            m = metrics(b4, water, g, thr)
            m.update({"date": d, "scene_type": SCENES[d], "time_utc": s.time_utc, "wind24_from_deg": s.wfrom24,
                      "wind24_from": P.compass(s.wfrom24), "wind24_ms": s.wspd24,
                      "wind6_from_deg": s.wfrom6, "wind6_ms": s.wspd6,
                      "lagoon_B4_p50": s.B4_p50, "station_B4": s.st_B4, "bloom_idx": s.bli_rel})
            rows.append(m)
    df = pd.DataFrame(rows)
    first = ["date", "scene_type", "time_utc", "b4_threshold", "plume_area_km2"]
    df = df[first + [c for c in df.columns if c not in first]]
    df.to_csv(OUT_CSV, index=False, float_format="%.4f")
    print(df[df.b4_threshold == B4_THR].T.to_string())
    print(df.pivot(index="date", columns="b4_threshold", values="plume_area_km2").round(1))

    # showcase: per scene true colour | B4 with plume outline
    n = len(SCENES)
    fig, axs = plt.subplots(n, 2, figsize=(11, 7.4 * n))
    mu = mouths_utm()
    for i, d in enumerate(SCENES):
        s = scan.loc[d]
        row = s.copy(); row["date"] = d
        rgb, _ = P.pictures(d)
        P.draw_map(axs[i, 0], rgb, row)
        b4, water = arrays[d]
        dmin = np.min([np.hypot(g["X"] - mx, g["Y"] - my) for mx, my in mu.values()], axis=0)
        lag = open_lagoon(water, g)
        plume = grow(lag & (dmin <= SEED_KM * 1000) & (b4 >= B4_THR), lag & (b4 >= B4_THR))
        a = axs[i, 1]
        lon, lat = TO_LL.transform(g["X"], g["Y"])
        show = np.where(water, b4, np.nan)
        P.draw_map(a, np.full((2, 2, 3), 217, dtype=np.uint8), row)  # frame, AOI, markers, wind arrow
        im = a.pcolormesh(lon, lat, show, cmap="viridis", vmin=0.01, vmax=0.08, shading="auto", zorder=0.5)
        a.contour(lon, lat, plume.astype(float), levels=[0.5], colors="red", linewidths=1.0, zorder=0.6)
        m = df[(df.date == d) & (df.b4_threshold == B4_THR)].iloc[0]
        axs[i, 0].set_title(f"{d}  {SCENES[d]}\ntrue colour (L2A),   wind 24 h from {P.compass(s.wfrom24)} {s.wspd24:.1f} m/s",
                            fontsize=10, loc="left")
        a.set_title(f"B4 reflectance (water); red line = plume B4 ≥ {B4_THR} connected to a mouth\n"
                    f"area {m.plume_area_km2:.0f} km², reaches {m.max_dist_from_mouths_km:.1f} km from the mouths, "
                    f"{m.min_dist_to_sensor_km:.1f} km from the sensor", fontsize=9, loc="left")
        fig.colorbar(im, ax=a, shrink=0.6, label="B4 reflectance")
    fig.suptitle("Nemunas plume scenes, spring flood. Orange triangles = Nemunas mouths (approx.); red circle = "
                 "Juodkrantė sensor sample point;\nwhite arrow = 24 h mean ERA5 wind (lagoon centre), pointing where "
                 "it blows TO; yellow = scan AOI", fontsize=11)
    fig.tight_layout(rect=[0, 0, 1, 0.97])
    fig.savefig(C.FIGURES / "12_plume_showcase.png", dpi=130); plt.close(fig)
    print("Saved fig 12, fig 10c and", OUT_CSV)


if __name__ == "__main__":
    main()
