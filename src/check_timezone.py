"""Determine the clock offset of the new-station logger by comparing with ERA5.

Station air temperature and wind speed are compared with ERA5 hourly t2m / 10 m wind speed at
the station. For each candidate offset (station clock = UTC + h, 10-min steps) we correlate the
*diurnal anomalies* (series minus 24 h rolling mean) per month.

Calibration: the old station (2020–21) is documented as UTC. The offset the method finds there is
the method's own bias (ERA5 grid-cell vs. mole micro-climate phase difference). The new-station
logger offset = best new-station offset − best old-station offset.

Run: uv run python -m src.check_timezone
"""
from __future__ import annotations

import ee
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src import config as C
from src.parse_juodkrante import _read_cols

NEW_AIR = {  # file -> (header_row, data_row, air temp col, wind col)
    "Juodkrantė_2022_Table10min_2022-06-30-2022-12-31.xlsx": (1, 2, "AirTC_Avg", "WS_ms_Avg"),
    "2023_Juodkrantė.xlsx": (0, 2, "AirTC_Avg", "WS_ms_Avg"),
    "Juodkrante_2024-01-01_2025-01-01_Table10min.xlsx": (0, 2, "AirTC_Avg", "WS_ms_Avg"),
    "Juodkrante_2025_Table10min.xlsx": (0, 2, "AirTC_Avg, C", "WS_ms_Avg"),
    "Juodkrantė_Table10min_2026-01-01_2026-09-14.xlsx": (1, 2, "AirTC_Avg, °C", "WS_ms_Avg"),
}
OLD_AIR = {  # documented UTC
    "Automatinės stoties meteo duomenys Juodkrantė 2020 metai.xlsx": (4, 5, "Oro temperatūra, °C", "Vid vėjo greitis, m/s"),
    "Automatinės stoties meteo duomenys Juodkrantė 2021 metai.xlsx": (6, 7, "Oro temperatūra, C°", "Vid vėjo greitis, m/s"),
}
OFFSETS_MIN = list(range(-120, 361, 10))


def station_series(files: dict, tag: str) -> pd.DataFrame:
    out = C.DATA_INTERIM / f"station_air_wind_{tag}.parquet"
    if out.exists():
        return pd.read_parquet(out)
    parts = [_read_cols(C.JUODKRANTE_DIR / f, h, d, {a: "air_t", w: "wind"}) for f, (h, d, a, w) in files.items()]
    df = pd.concat(parts).drop_duplicates("ts_raw").sort_values("ts_raw")
    df.loc[(df.wind < 0) | (df.wind > 60), "wind"] = np.nan
    df.loc[(df.air_t < -40) | (df.air_t > 45) | (df.air_t == 0), "air_t"] = np.nan
    df.to_parquet(out)
    return df


def era5_series() -> pd.DataFrame:
    out = C.DATA_INTERIM / "era5_station_t2m_wind.parquet"
    if out.exists():
        return pd.read_parquet(out)
    ee.Initialize(project=C.EE_PROJECT)
    pt = ee.Geometry.Point(C.STATION_LON, C.STATION_LAT)
    rows = []
    for start in pd.date_range("2020-01-01", "2026-09-01", freq="MS"):
        end = start + pd.DateOffset(months=1)
        col = (ee.ImageCollection("ECMWF/ERA5/HOURLY")
               .filterDate(str(start.date()), str(end.date()))
               .select(["temperature_2m", "u_component_of_wind_10m", "v_component_of_wind_10m"]))
        rows += col.getRegion(pt, 1000).getInfo()[1:]
    df = pd.DataFrame(rows, columns=["id", "lon", "lat", "time", "t2m", "u10", "v10"])
    df["time_utc"] = pd.to_datetime(df["time"], unit="ms", utc=True)
    df["t2m"] = df["t2m"] - 273.15
    df["ws10"] = np.hypot(df.u10, df.v10)
    df = df[["time_utc", "t2m", "u10", "v10", "ws10"]].drop_duplicates("time_utc").sort_values("time_utc")
    df.to_parquet(out)
    return df


def anomaly(s: pd.Series) -> pd.Series:
    return s - s.rolling("24h", center=True, min_periods=12).mean()


def offset_table(st: pd.DataFrame, er: pd.DataFrame) -> pd.DataFrame:
    s10 = st.set_index("ts_raw")[["air_t", "wind"]].sort_index()
    s10 = s10[~s10.index.duplicated()]
    # centred 1 h mean at the native resolution (handles irregular old-station stamps)
    sm = s10.rolling("60min", center=True, min_periods=2).mean()
    er_a = pd.DataFrame({"a_er": anomaly(er.t2m), "w_er": anomaly(er.ws10)})
    out = []
    for m_off in OFFSETS_MIN:
        x = sm.copy()
        x.index = (x.index - pd.Timedelta(minutes=m_off)).tz_localize("UTC")
        x = x.reindex(er.index, method="nearest", tolerance=pd.Timedelta("6min"))
        j = pd.concat([er_a, anomaly(x.air_t).rename("a_st"), anomaly(x.wind).rename("w_st")], axis=1)
        for m, g in j.groupby(j.index.tz_localize(None).to_period("M")):
            n = g[["a_st", "a_er"]].dropna().shape[0]
            if n < 200:
                continue
            out.append({"offset_h": m_off / 60, "month": str(m), "n": n,
                        "r_air": g.a_st.corr(g.a_er), "r_wind": g.w_st.corr(g.w_er)})
    return pd.DataFrame(out)


def summarise(res: pd.DataFrame, label: str) -> float:
    med = res.groupby("offset_h")[["r_air", "r_wind"]].median()
    best_air, best_wind = med.r_air.idxmax(), med.r_wind.idxmax()
    per_month = res.loc[res.groupby("month")["r_air"].idxmax()]
    print(f"\n[{label}] best overall offset: air {best_air:+.2f} h (r={med.r_air.max():.3f}), "
          f"wind {best_wind:+.2f} h (r={med.r_wind.max():.3f}); months={res.month.nunique()}")
    summer = per_month[per_month.month.str[5:7].isin(["04", "05", "06", "07", "08", "09", "10"])].offset_h
    winter = per_month[~per_month.month.str[5:7].isin(["04", "05", "06", "07", "08", "09", "10"])].offset_h
    print(f"  per-month best (air): summer(Apr–Oct) median {summer.median():+.2f} h, "
          f"winter median {winter.median():+.2f} h")
    return best_air


def main():
    er = era5_series().set_index("time_utc")
    res_old = offset_table(station_series(OLD_AIR, "old"), er)
    res_new = offset_table(station_series(NEW_AIR, "new"), er)
    res_old["station"], res_new["station"] = "old (UTC, calibration)", "new"
    res = pd.concat([res_old, res_new])
    res.to_csv(C.DATA_PROCESSED / "timezone_offset_check.csv", index=False)

    b_old = summarise(res_old, "old station, documented UTC")
    b_new = summarise(res_new, "new station")
    print(f"\n=> method bias {b_old:+.2f} h; new-station logger clock ≈ UTC{b_new - b_old:+.2f} h")

    fig, axes = plt.subplots(1, 2, figsize=(13, 4.5), sharey=True)
    for ax, (lab, r) in zip(axes, [("Old station 2020–21 (documented UTC)", res_old), ("New station 2022–26", res_new)]):
        for var, c in (("r_air", "C3"), ("r_wind", "C0")):
            q = r.groupby("offset_h")[var].quantile([0.25, 0.5, 0.75]).unstack()
            ax.plot(q.index, q[0.5], c, label=f"{'air temperature' if var == 'r_air' else 'wind speed'} (median)")
            ax.fill_between(q.index, q[0.25], q[0.75], color=c, alpha=0.2)
        b = r.groupby("offset_h").r_air.median().idxmax()
        ax.axvline(b, color="C3", ls="--", lw=1)
        ax.set_title(f"{lab}\nbest air-temp offset {b:+.2f} h")
        ax.set_xlabel("assumed logger clock offset h (clock = UTC + h)")
        ax.grid(alpha=0.3)
    axes[0].set_ylabel("monthly corr. of diurnal anomalies vs ERA5")
    axes[0].legend(loc="lower right")
    fig.suptitle(f"Logger clock check vs ERA5 – new station ≈ UTC{b_new - b_old:+.2f} h after calibration on old (UTC) station")
    fig.tight_layout()
    fig.savefig(C.FIGURES / "00_timezone_offset_check.png", dpi=150)
    print("saved figure")


if __name__ == "__main__":
    main()
