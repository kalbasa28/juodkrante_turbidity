"""Parse all Juodkrantė station files into one clean UTC turbidity table.

Step 1 (slow, cached): each xlsx -> data/interim/raw_<stem>.parquet with the columns we need
(timestamp as written, turbidity, wind speed) – no time-zone or QC logic yet.
Step 2: harmonise -> data/processed/juodkrante_turbidity.parquet

Run:  uv run python -m src.parse_juodkrante [--refresh]
"""
from __future__ import annotations

import sys
from dataclasses import dataclass

import numpy as np
import openpyxl
import pandas as pd

from src import config as C


@dataclass
class FileSpec:
    name: str
    sensor: str  # old / new
    tz: str  # "UTC" or "UTC+3" (fixed offset, no DST – see docs/decisions.md D-TZ)
    header_row: int  # 0-based row index holding the column names we match on
    data_row: int  # first data row
    turb_col: str  # exact header text of turbidity column
    unit: str  # unit as labelled in the file
    wind_col: str | None = None
    wind_file: str | None = None  # separate meteo file (old station 2020–21)


FILES = [
    FileSpec("Automatinės stoties hidro duomenys Juodkrantė 2020 metai.xlsx", "old", "UTC", 4, 5,
             "Drumstumas, NTU", "NTU", wind_file="Automatinės stoties meteo duomenys Juodkrantė 2020 metai.xlsx"),
    FileSpec("Automatinės stoties hidro duomenys Juodkrantė 2021 metai.xlsx", "old", "UTC", 6, 7,
             "Drumstumas, NTU", "NTU", wind_file="Automatinės stoties meteo duomenys Juodkrantė 2021 metai.xlsx"),
    FileSpec("Juodkrantė 2022_Table10min_2022-01-01-2022-02-28_sena_stotis.xlsx", "old", "UTC", 5, 7,
             "Turbidity, FBU", "FBU"),  # tz untestable (no air temp); assumed UTC like 2020–21
    FileSpec("Juodkrantė_2022_Table10min_2022-06-30-2022-12-31.xlsx", "new", "UTC+3", 1, 2,
             "Turb_ss_Avg", "FNU", wind_col="WS_ms_Avg"),
    FileSpec("2023_Juodkrantė.xlsx", "new", "UTC+3", 0, 2, "Turb_ss_Avg", "FNU", wind_col="WS_ms_Avg"),
    FileSpec("Juodkrante_2024-01-01_2025-01-01_Table10min.xlsx", "new", "UTC+3", 0, 2,
             "Turb_ss_Avg_FNU", "FNU", wind_col="WS_ms_Avg"),
    FileSpec("Juodkrante_2025_Table10min.xlsx", "new", "UTC+3", 0, 2, "Turb_ss_Avg, fnu", "FNU", wind_col="WS_ms_Avg"),
    FileSpec("Juodkrantė_Table10min_2026-01-01_2026-09-14.xlsx", "new", "UTC+3", 1, 2,
             "Turb_ss_Avg, fnu", "FNU", wind_col="WS_ms_Avg"),
]

WIND_OLD_COL = "Vid vėjo greitis, m/s"


def _read_cols(path, header_row: int, data_row: int, wanted: dict[str, str]) -> pd.DataFrame:
    """Read selected columns (header text -> output name) + first column as timestamp."""
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb.worksheets[0]
    rows = ws.iter_rows(values_only=True)
    header = None
    out: dict[str, list] = {"ts_raw": [], **{v: [] for v in wanted.values()}}
    for i, row in enumerate(rows):
        if i == header_row:
            header = [str(h).strip() if h is not None else "" for h in row]
            idx = {}
            for h, name in wanted.items():
                if h not in header:
                    raise KeyError(f"{path.name}: column {h!r} not in header {header}")
                idx[name] = header.index(h)
        if i < data_row:
            continue
        if row[0] is None or (isinstance(row[0], str) and not row[0].strip()):
            continue  # blank trailing rows (2020 files end with ' ' cells)
        out["ts_raw"].append(row[0])
        for name, j in idx.items():
            out[name].append(row[j] if j < len(row) else None)
    wb.close()
    df = pd.DataFrame(out)
    for name in wanted.values():
        df[name] = pd.to_numeric(df[name], errors="coerce")  # 'NAN', 'NaN' strings -> NaN
    df["ts_raw"] = pd.to_datetime(df["ts_raw"])
    return df


def cache_raw(spec: FileSpec, refresh: bool = False) -> pd.DataFrame:
    out = C.DATA_INTERIM / f"raw_{spec.name.rsplit('.', 1)[0]}.parquet"
    if out.exists() and not refresh:
        return pd.read_parquet(out)
    print(f"reading {spec.name} …", flush=True)
    wanted = {spec.turb_col: "turbidity"}
    if spec.wind_col:
        wanted[spec.wind_col] = "wind_speed"
    df = _read_cols(C.JUODKRANTE_DIR / spec.name, spec.header_row, spec.data_row, wanted)
    if spec.wind_file:
        mpath = C.JUODKRANTE_DIR / spec.wind_file
        m = _read_cols(mpath, spec.header_row, spec.data_row, {WIND_OLD_COL: "wind_speed"})
        m = m.drop_duplicates("ts_raw")
        df = df.merge(m, on="ts_raw", how="left")
    df.to_parquet(out)
    return df


def to_utc(ts: pd.Series, tz: str) -> pd.Series:
    """Logger clocks are fixed offsets. The new station is UTC+3 all year (no DST jumps on switch days;
    ERA5 comparison in src/check_timezone.py), contrary to the metadata ("local time with DST")."""
    offset_h = {"UTC": 0, "UTC+3": 3}[tz]
    return (ts - pd.Timedelta(hours=offset_h)).dt.tz_localize("UTC")


def in_periods(t: pd.Series, periods) -> pd.Series:
    mask = pd.Series(False, index=t.index)
    for a, b in periods:
        a = pd.Timestamp(a, tz="UTC")
        b = pd.Timestamp(b, tz="UTC") + pd.Timedelta(days=1)
        mask |= (t >= a) & (t < b)
    return mask


def spike_flag(df: pd.DataFrame, window: str = "3h", k: float = 5.0) -> pd.Series:
    """True where value deviates from rolling median by > k * rolling MAD (min abs 5 units)."""
    s = df.set_index("time_utc")["turbidity"]
    med = s.rolling(window, center=True, min_periods=5).median()
    mad = (s - med).abs().rolling(window, center=True, min_periods=5).median()
    thr = np.maximum(k * 1.4826 * mad, 5.0)
    flag = (s - med).abs() > thr
    return pd.Series(flag.fillna(False).to_numpy(), index=df.index)


def build(refresh: bool = False) -> pd.DataFrame:
    parts = []
    for spec in FILES:
        raw = cache_raw(spec, refresh)
        d = pd.DataFrame({
            "time_local_or_utc": raw["ts_raw"],
            "turbidity": raw["turbidity"],
            "wind_speed": raw.get("wind_speed", pd.Series(np.nan, index=raw.index)),
        })
        d["time_utc"] = to_utc(d["time_local_or_utc"], spec.tz)
        d["unit"] = spec.unit
        d["sensor"] = spec.sensor
        d["source_file"] = spec.name
        parts.append(d)
    df = pd.concat(parts, ignore_index=True)

    # Cleaning rules (logged in docs/decisions.md)
    df.loc[df["turbidity"] <= 0, "turbidity"] = np.nan  # zeros = no data
    df.loc[(df["wind_speed"] < 0) | (df["wind_speed"] > C.WIND_MAX_MS), "wind_speed"] = np.nan  # error codes 335/852/1000

    df = df.sort_values("time_utc")
    n_dup = df.duplicated("time_utc").sum()
    df = df.drop_duplicates("time_utc", keep="first").reset_index(drop=True)

    t, turb = df["time_utc"], df["turbidity"]
    plaus = in_periods(t, C.PLAUSIBLE_PERIODS)
    is_new = df["sensor"] == "new"

    # Artifact: periodic ~1220 / ~1800 FNU single readings (mostly minute :40) from 2025-11 on.
    # Kept in the table, but excluded from spike statistics and match-up medians.
    df["artifact"] = turb > C.ARTIFACT_FNU

    # Period flag + value rules. qc_reason records why a value is not 'good'.
    reason = pd.Series("", index=df.index, dtype=object)
    reason[~is_new] = "old station, unit unclear"
    reason[is_new & ~plaus] = "outside plausible period"
    reason[is_new & plaus & (turb < C.UNDER_ICE_FNU)] = f"< {C.UNDER_ICE_FNU} FNU (likely under ice)"
    reason[turb.isna()] = "no data"
    df["qc_flag"] = np.where(turb.isna(), "missing", np.where(reason == "", "good", "suspect"))
    df["qc_reason"] = reason

    clean = df.loc[~df["artifact"]]
    df["spike"] = False
    df.loc[clean.index, "spike"] = (spike_flag(clean) & clean["turbidity"].notna()).to_numpy()

    cols = ["time_utc", "turbidity", "unit", "sensor", "qc_flag", "qc_reason", "artifact", "spike",
            "wind_speed", "source_file"]
    df = df[cols]
    out = C.DATA_PROCESSED / "juodkrante_turbidity.parquet"
    df.to_parquet(out)
    print(f"wrote {out} ({len(df)} rows, {n_dup} duplicate timestamps dropped)")
    return df


if __name__ == "__main__":
    build(refresh="--refresh" in sys.argv)
