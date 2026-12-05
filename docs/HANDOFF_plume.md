# Handoff: plume picture + wind + does it reach the sensor (2026-12-05)

Read `docs/STATUS.md` first for project context. This is a side task, NOT Phase 3 of PLAN.md – do not start Phase 3.

## What Rokas asked for
1. **A Sentinel-2 picture that clearly shows a turbidity plume** in the Curonian Lagoon (Lithuanian part).
2. **How wind direction affects where the plume goes.**
3. **Whether the plume ever reaches the Juodkrantė sensor.**

## What exists
- `src/plume_explore.py` – written by a previous agent that had **no network access**. It compiles but has
  **never been run**. Expect to fix bugs. Run: `uv run python -m src.plume_explore` (`--refresh` redoes the scan).
- `run_plume_explore.command` – double-click launcher from the same attempt; not needed in a terminal session (Rokas can delete it).

What the script does:
- **Scan:** daily L2A mosaics (`COPERNICUS/S2_SR_HARMONIZED` + Cloud Score+ `cs_cdf`), Mar–Nov 2017–2026, over a lagoon
  polygon (`AOI_COORDS`) masked with JRC GSW occurrence ≥ 90 %. Per day it records:
  - clear fraction (cs_cdf ≥ 0.6);
  - lagoon B2–B5 p10/p50/p90;
  - station sample-point 3×3 median (`src.turbidity_contrast.window_geom`);
  - ERA5 (`ECMWF/ERA5/HOURLY`) u10/v10 at the lagoon centre, mean over the 6 h and 24 h before the overpass.

  Batched per year with `getInfo` and cached to `data/processed/plume_scan.csv`.
- **Derived:**
  - ice = lagoon B2 p50 > 0.08;
  - plume contrast = B4 p90 / p10;
  - `st_rel` = station B4 / lagoon median B4 (above 1 means the sensor sits in more turbid water);
  - wind FROM direction;
  - in-situ median ±60 min from `data/processed/juodkrante_turbidity.parquet` (non-artifact; flag reported).
- **Outputs:**
  - `outputs/figures/10_plume_candidates.png` – top 24 by contrast (≥ 85 % clear, no ice), true colour + station + wind arrow + sensor value;
  - `outputs/figures/plume/<date>.png` – true colour + B4 water map per candidate;
  - `outputs/figures/11_station_vs_wind.png` – polar plot + 8-sector boxplot of `st_rel` vs 24 h wind direction (all clear scenes, all years, independent of in-situ QC).

## Things likely to break or need judgement
- **Earth Engine:** project `turbidity-515518`, gcloud ADC. If auth has expired, Rokas runs the command in STATUS.md.
- **Memory / timeout:** the `getInfo` per year may hit EE memory or time limits. Fallback: split by month, or `Export.table.toDrive` (Drive scope is blocked – avoid), or reduce scale 120 → 200 m.
- **Mosaic band names:** `filter(listContains('system:band_names','cs_cdf'))` after `linkCollection` – check that it works. Otherwise build per-image and mosaic after.
- **`AOI_COORDS` west edge** is hand-drawn to keep Baltic Sea pixels out. **Verify on one picture** that no sea pixels are inside (overlay the polygon) and that the Juodkrantė sample point (21.1301 E) is inside.
- **Contrast ranking:** "high contrast" may also pick **cyanobacteria blooms** (late summer, green/bright) and cloud edges, not only sediment plumes.
  - Look at the pictures.
  - A sediment plume is brown/red-bright and usually comes from the Nemunas delta (Atmata/Skirvytė mouths, ~55.27–55.35 N, 21.2–21.3 E) and spreads N/NW. Spring (Mar–May, high discharge) is the most likely season.
  - Consider adding a bloom check (e.g. B5 vs B4, or `B5 − (B4+B6)/2`) and ranking sediment-like scenes separately.
- **Wind is ERA5 at one lagoon point** (~0.25° grid). Arrows point where the wind blows TO; the `wfrom` columns are meteorological "from".
- **Sensor:** trustworthy in-situ exists only in the plausible periods (see STATUS / `config.PLAUSIBLE_PERIODS`). Most plume days won't have good in-situ data. That is why fig 11 uses satellite red at the station instead.

## What "done" looks like
1. Run the script, fix it, and **look at the candidate pictures yourself**. Pick 1–3 clear sediment-plume scenes. Make one clean showcase figure: true colour + B4 map, sensor and Nemunas mouths marked, wind arrow.
2. For wind:
   - Pick a few plume scenes with different wind directions (or sequences of consecutive clear days) and describe where the plume went.
   - Use fig 11 to answer "does turbid water reach the sensor, and under which winds".
   - Give counts per sector, and state caveats: correlation only, ERA5 point wind, the station is near the shore.
3. A short plain-English summary for Rokas (in the chat, or `outputs/plume_summary.md`).
4. Log choices in `docs/decisions.md` (D-PLUME-…) and commit.

Do not change config, QC rules or the provisional sample point. Stop and ask Rokas about real contradictions.
