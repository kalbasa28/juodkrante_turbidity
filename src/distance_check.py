"""How far offshore can the satellite sample point move without losing the link to the in-situ sensor?

For every L2A overpass, 3×3 median reflectance at windows 100…1000 m due east of the logged
station position. Using the clear, ice-free overpasses with good in-situ data ±1 h (same rules as
src/turbidity_contrast.py), it reports:
  - spatial homogeneity: ratio of reflectance at distance d to the 100 m point
  - match-up quality: Spearman ρ of reflectance vs in-situ turbidity at each distance

Run: uv run python -m src.distance_check [--refresh]
"""
from __future__ import annotations

import sys

import ee
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src import config as C
from src.station_location import TO_UTM
from src.turbidity_contrast import CSP, L2A, insitu_median, window_geom

DISTANCES = [100, 150, 250, 400, 600, 1000]  # metres east of logged station
BANDS = ["B2", "B3", "B4", "B5", "B8"]
OUT = C.DATA_INTERIM / "distance_check.csv"


def extract(refresh: bool = False) -> pd.DataFrame:
    if OUT.exists() and not refresh:
        return pd.read_csv(OUT, parse_dates=["time_utc"])
    sx, sy = TO_UTM.transform(C.STATION_LON, C.STATION_LAT)
    fc = ee.FeatureCollection([ee.Feature(window_geom(sx + d, sy), {"dist": d}) for d in DISTANCES])
    def per_image(im):
        r = im.select(BANDS + ["cs_cdf"]).reduceRegions(fc, ee.Reducer.median(), 10, "EPSG:32634")
        return r.map(lambda f: f.set({"id": im.get("system:index"), "t": im.get("system:time_start")}))

    rows = []  # one request per year: EE aborts queries above 5000 elements
    for y in range(2022, 2027):
        a, b = max(f"{y}-01-01", C.NEW_STATION_START), min(f"{y + 1}-01-01", "2026-09-15")
        col = (ee.ImageCollection(L2A).filterBounds(fc.geometry()).filterDate(a, b)
               .linkCollection(ee.ImageCollection(CSP), ["cs_cdf"]))
        rows += col.map(per_image).flatten().getInfo()["features"]
        print(y, len(rows), flush=True)
    df = pd.DataFrame([r["properties"] for r in rows])
    df["time_utc"] = pd.to_datetime(df.t, unit="ms", utc=True)
    df["date"] = df.time_utc.dt.date
    df = df.sort_values(["date", "id"])
    keep = df.drop_duplicates("date")["id"]  # one tile per day (T34UDG first)
    df = df[df.id.isin(keep)].drop(columns="date")
    df.to_csv(OUT, index=False)
    return df


def main():
    ee.Initialize(project=C.EE_PROJECT)
    df = extract("--refresh" in sys.argv)
    for b in BANDS:
        df[b] = df[b] / 10000
    ins = pd.read_parquet(C.DATA_PROCESSED / "juodkrante_turbidity.parquet")
    times = df.drop_duplicates("id")[["id", "time_utc"]]
    times = insitu_median(times, ins)
    df = df.merge(times[["id", "turb"]], on="id")

    # a scene counts only if EVERY window is clear and ice-free -> same scenes at all distances
    ok = df.groupby("id").apply(lambda g: (g.cs_cdf >= 0.8).all() and (g.B2 < 0.08).all()
                                and len(g) == len(DISTANCES), include_groups=False)
    d = df[df.id.isin(ok[ok].index) & df.turb.notna()].copy()
    n = d.id.nunique()

    wide = d.pivot(index="id", columns="dist", values=["B4", "B5"])
    turb = d.drop_duplicates("id").set_index("id").turb.reindex(wide.index)
    rows = []
    for dist in DISTANCES:
        r = {"dist_m": dist}
        for b in ("B4", "B5"):
            ratio = wide[(b, dist)] / wide[(b, 100)]
            r[f"{b}_ratio_median"] = ratio.median()
            r[f"{b}_ratio_p10"] = ratio.quantile(0.1)
            r[f"{b}_ratio_p90"] = ratio.quantile(0.9)
            r[f"{b}_rho"] = pd.concat([wide[(b, dist)], turb], axis=1).corr("spearman").iloc[0, 1]
        rows.append(r)
    res = pd.DataFrame(rows)
    print(f"{n} clear, ice-free overpasses (all windows) with good in-situ ±1 h")
    print(res.round(3).to_string(index=False))
    res.round(4).to_csv(C.DATA_PROCESSED / "distance_check_summary.csv", index=False)

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(13, 4.5))
    for b, c in (("B4", "#e76f51"), ("B5", "#264653")):
        a1.plot(res.dist_m, res[f"{b}_ratio_median"], "o-", color=c, label=f"{b} median")
        a1.fill_between(res.dist_m, res[f"{b}_ratio_p10"], res[f"{b}_ratio_p90"], color=c, alpha=0.15,
                        label=f"{b} 10–90 % of scenes")
        a2.plot(res.dist_m, res[f"{b}_rho"], "o-", color=c, label=b)
    a1.axhline(1, color="k", lw=0.8)
    a1.set_xlabel("distance east of logged station, m")
    a1.set_ylabel("reflectance / reflectance at 100 m")
    a1.set_title("Is the water the same further out?")
    a1.legend(fontsize=8)
    a1.grid(alpha=0.3)
    a2.set_xlabel("distance east of logged station, m")
    a2.set_ylabel("Spearman ρ with in-situ turbidity")
    a2.set_title(f"Does it still track the sensor? (n = {n} scenes)")
    a2.legend(fontsize=8)
    a2.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(C.FIGURES / "04c_distance_check.png", dpi=130)
    print("saved 04c_distance_check.png")


if __name__ == "__main__":
    main()
